"""Client gọi API cloudinverter.net (Senergytec) cho biến tần Senergy.

Hỗ trợ cả hai loại tài khoản mà không cần bắt 'sign' thủ công bằng DevTools:
1. Tài khoản thành viên (www.cloudinverter.net):
   - UserLogin_v1 -> lấy JWT token + MemberAutoID
   - GroupList + GroupDetailList -> liệt kê biến tần
   - InverterDetailInfoNewone -> đọc dữ liệu realtime
   - dayProductionAndConsumptionAreaTime -> lịch sử 1 phút/điểm của 1 ngày
2. Tài khoản kỹ thuật viên (service.cloudinverter.net):
   - v2/operation/login -> xác thực kỹ thuật viên
   - v2/operation/getpage + terminaluserinfo -> liệt kê khách hàng
   - getEncryptPWD + UserLogin -> đăng nhập vào tài khoản khách đã chọn
   - GroupList + GroupDetailList -> liệt kê biến tần của khách
   - InverterDetailInfoNewone -> đọc dữ liệu realtime

Vẫn giữ tương thích ngược với các entry v0.2.x đã lưu sẵn login_sign/data_sign.
"""
from __future__ import annotations

from datetime import date, datetime
import json
import logging
from typing import Any

import aiohttp

from .const import (
    BASE_V2_URL,
    ACCOUNT_TYPE_MEMBER,
    ACCOUNT_TYPE_TECHNICIAN,
    BASE_URL,
    SERVICE_INVERTER_URL,
    SERVICE_IOT_URL,
    SERVICE_V2_URL,
)
from .crypto import decrypt_member_password, generate_sign

_LOGGER = logging.getLogger(__name__)

# Endpoint cần token: thiếu token hoặc token hết hạn thì máy chủ trả 404
# (không phải 401) với nội dung rỗng.
_AUTH_FAIL_STATUS = (401, 404)


class SenergyApiError(Exception):
    """Lỗi chung khi gọi API."""


class SenergyAuthError(SenergyApiError):
    """Lỗi đăng nhập / token hết hạn và không đăng nhập lại được."""


class SenergyCloudApi:
    """Wrapper gọi các endpoint của cloudinverter.net (thành viên & kỹ thuật viên)."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        member_id: str,
        password: str,
        login_sign: str | None = None,
        token: str | None = None,
        member_auto_id: str | None = None,
        account_type: str = ACCOUNT_TYPE_MEMBER,
        customer_member_id: str | None = None,
    ) -> None:
        self._session = session
        self._member_id = member_id
        self._password = password
        self._login_sign = login_sign or None
        self._account_type = account_type or ACCOUNT_TYPE_MEMBER
        self._customer_member_id = customer_member_id or None
        self.token: str | None = token
        self.member_auto_id: str | None = member_auto_id

    @property
    def _inverter_base_url(self) -> str:
        if self._account_type == ACCOUNT_TYPE_TECHNICIAN:
            return SERVICE_INVERTER_URL
        return BASE_URL

    async def _post_raw(
        self,
        url: str,
        params: dict[str, Any],
        *,
        override_sign: str | None = None,
        auth: bool = False,
    ) -> Any:
        payload = {"sign": override_sign or generate_sign(params), **params}
        headers = {"Content-Type": "application/json"}
        if auth:
            if not self.token:
                await self.async_login()
            headers["Authorization"] = self.token or ""

        try:
            async with self._session.post(
                url, json=payload, headers=headers
            ) as resp:
                if resp.status in _AUTH_FAIL_STATUS and auth:
                    await self.async_login()
                    headers["Authorization"] = self.token or ""
                    async with self._session.post(
                        url, json=payload, headers=headers
                    ) as resp2:
                        resp2.raise_for_status()
                        return await resp2.json(content_type=None)
                resp.raise_for_status()
                return await resp.json(content_type=None)
        except SenergyApiError:
            raise
        except aiohttp.ClientError as err:
            raise SenergyApiError(f"Lỗi kết nối API {url}: {err}") from err
        except ValueError as err:
            raise SenergyApiError(f"Phản hồi không phải JSON từ {url}: {err}") from err

    async def _post(
        self,
        endpoint: str,
        payload: dict[str, Any],
        auth: bool = True,
        override_sign: str | None = None,
    ) -> Any:
        url = f"{self._inverter_base_url}/{endpoint}"
        return await self._post_raw(
            url, payload, override_sign=override_sign, auth=auth
        )

    async def async_tech_login(self) -> dict[str, Any]:
        """Xác thực tài khoản kỹ thuật viên qua v2/operation/login."""
        params = {
            "MemberID": self._member_id,
            "PassWord": self._password,
        }
        data = await self._post_raw(
            f"{SERVICE_V2_URL}/operation/login", params, auth=False
        )
        if not isinstance(data, dict) or data.get("status") != "success":
            raise SenergyAuthError(
                "Đăng nhập tài khoản kỹ thuật viên thất bại, kiểm tra lại MemberID/PassWord"
            )
        _LOGGER.debug("Senergy: đăng nhập kỹ thuật viên thành công")
        return data

    async def async_list_customers(self) -> list[dict[str, Any]]:
        """Lấy toàn bộ danh sách khách hàng thuộc tài khoản kỹ thuật viên."""
        page_params = {
            "MemberID": self._member_id,
            "OperationName": "",
            "Search": "",
            "status": 0,
            "GoodsID": "",
            "InstallDate": "",
        }
        pages_raw = await self._post_raw(
            f"{SERVICE_V2_URL}/operation/getpage", page_params, auth=False
        )
        try:
            total_pages = max(1, int(pages_raw))
        except (TypeError, ValueError):
            total_pages = 1

        now = datetime.now()
        in_date = now.strftime("%Y-%m-%d")
        in_time = now.strftime("%H:%M:%S")

        customers: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for page in range(1, total_pages + 1):
            params = {
                "MemberID": self._member_id,
                "OperationName": "",
                "Page": page,
                "Search": "",
                "inDate": in_date,
                "inTime": in_time,
                "status": 0,
                "GoodsID": "",
                "InstallDate": "",
            }
            items = await self._post_raw(
                f"{SERVICE_V2_URL}/operation/terminaluserinfo",
                params,
                auth=False,
            )
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                mid = str(item.get("MemberID") or "").strip()
                if not mid or mid in seen_ids:
                    continue
                seen_ids.add(mid)
                customers.append(item)
        return customers

    async def async_login_as_customer(self, customer_member_id: str) -> None:
        """Từ tài khoản kỹ thuật viên, lấy phiên đăng nhập của khách hàng."""
        enc_pwd = await self._post_raw(
            f"{SERVICE_INVERTER_URL}/getEncryptPWD",
            {"MemberID": customer_member_id},
            auth=False,
        )
        if not isinstance(enc_pwd, str) or not enc_pwd:
            raise SenergyAuthError(
                f"Không lấy được thông tin đăng nhập của khách {customer_member_id}"
            )
        try:
            cust_user, cust_pass = decrypt_member_password(enc_pwd)
        except Exception as err:
            raise SenergyAuthError(
                f"Không giải mã được thông tin khách {customer_member_id}: {err}"
            ) from err

        login_params = {
            "MemberID": cust_user,
            "Password": cust_pass,
            "remember": False,
            "type": "1",
        }
        data = await self._post_raw(
            f"{SERVICE_INVERTER_URL}/UserLogin", login_params, auth=False
        )
        if not isinstance(data, dict) or data.get("status") != "ok" or not data.get("token"):
            raise SenergyAuthError(
                f"Không mở được phiên dữ liệu của khách {customer_member_id}"
            )

        self._customer_member_id = customer_member_id
        self.token = data["token"]
        self.member_auto_id = str(data.get("MemberAutoID") or "")
        _LOGGER.debug(
            "Senergy: mở phiên khách %s thành công (MemberAutoID=%s)",
            customer_member_id,
            self.member_auto_id,
        )

    async def async_login(self) -> None:
        """Đăng nhập lấy JWT token + MemberAutoID (hỗ trợ cả thành viên & kỹ thuật viên)."""
        if self._account_type == ACCOUNT_TYPE_TECHNICIAN:
            await self.async_tech_login()
            if self._customer_member_id:
                await self.async_login_as_customer(self._customer_member_id)
            return

        params = {
            "MemberID": self._member_id,
            "Password": self._password,
            "remember": True,
            "type": "1",
        }
        data = await self._post_raw(
            f"{BASE_URL}/UserLogin_v1",
            params,
            override_sign=self._login_sign,
            auth=False,
        )
        if not isinstance(data, dict) or data.get("status") != "ok" or not data.get("token"):
            raise SenergyAuthError(
                "Đăng nhập thất bại, kiểm tra lại MemberID/Password"
            )

        self.token = data["token"]
        self.member_auto_id = str(data.get("MemberAutoID") or "")
        _LOGGER.debug(
            "Senergy: đăng nhập thành công, MemberAutoID=%s", self.member_auto_id
        )

    async def async_get_group_list(self) -> dict[str, Any]:
        """Lấy danh sách trạm/nhà máy của MemberAutoID hiện tại."""
        if not self.member_auto_id:
            await self.async_login()
        data = await self._post(
            "GroupList",
            {"MemberAutoID": self.member_auto_id, "inputValue": ""},
        )
        return data if isinstance(data, dict) else {}

    async def async_get_group_detail_list(self, group_auto_id: str) -> dict[str, Any]:
        """Lấy danh sách biến tần trong 1 trạm."""
        data = await self._post(
            "GroupDetailList",
            {"GroupAutoID": str(group_auto_id)},
        )
        return data if isinstance(data, dict) else {}

    async def async_list_inverters(self) -> list[dict[str, str]]:
        """Liệt kê tất cả biến tần thuộc phiên thành viên/khách hiện tại."""
        group_data = await self.async_get_group_list()
        groups = group_data.get("AllGroupList") or []
        inverters: list[dict[str, str]] = []
        seen: set[str] = set()
        for grp in groups:
            if not isinstance(grp, dict):
                continue
            grp_id = str(grp.get("AutoID") or "").strip()
            grp_name = str(grp.get("GoodsTypeName") or "").strip()
            if not grp_id:
                continue
            detail = await self.async_get_group_detail_list(grp_id)
            for inv in detail.get("AllInverterList") or []:
                if not isinstance(inv, dict):
                    continue
                gid = str(inv.get("GoodsID") or "").strip()
                if not gid or gid in seen:
                    continue
                seen.add(gid)
                inverters.append(
                    {
                        "goods_id": gid,
                        "goods_name": str(inv.get("GoodsName") or gid).strip(),
                        "model_name": str(inv.get("ModelName") or "").strip(),
                        "group_name": grp_name,
                    }
                )
        return inverters

    async def async_list_customer_inverters(
        self, customer_member_id: str
    ) -> list[dict[str, str]]:
        """Mở phiên khách hàng (từ kỹ thuật viên) và liệt kê các biến tần của khách."""
        await self.async_login_as_customer(customer_member_id)
        return await self.async_list_inverters()

    async def async_get_inverter_detail(
        self, goods_id: str, data_sign: str | None = None
    ) -> dict[str, Any]:
        """Lấy dữ liệu chi tiết realtime của 1 biến tần (endpoint chính)."""
        if not self.member_auto_id:
            await self.async_login()
        params = {
            "GoodsID": goods_id,
            "MemberAutoID": self.member_auto_id,
        }
        data = await self._post(
            "InverterDetailInfoNewone",
            params,
            override_sign=data_sign or None,
        )
        if not isinstance(data, dict) or "GoodsID" not in data:
            # Token có thể hết hạn dù HTTP 200 -> đăng nhập lại 1 lần rồi thử lại
            await self.async_login()
            params = {
                "GoodsID": goods_id,
                "MemberAutoID": self.member_auto_id,
            }
            data = await self._post(
                "InverterDetailInfoNewone",
                params,
                override_sign=data_sign or None,
            )
        return data if isinstance(data, dict) else {}

    async def async_get_day_history(
        self, goods_id: str, day: date
    ) -> list[dict[str, Any]]:
        """Lấy các mẫu công suất 1 phút/điểm của 1 ngày.

        Máy chủ chỉ nhận 1 ngày mỗi lần gọi. Ngày không có dữ liệu trả list rỗng.
        """
        data = await self._post(
            "dayProductionAndConsumptionAreaTime",
            {"GoodsID": goods_id, "date": day.isoformat()},
        )
        if not isinstance(data, dict):
            raise SenergyApiError(
                f"Phản hồi lịch sử ngày {day.isoformat()} không đúng định dạng"
            )
        rows = data.get("Data")
        if not isinstance(rows, list):
            return []
        return [row for row in rows if isinstance(row, dict) and row.get("inTime")]

    async def async_get_history_workbook(
        self, goods_id: str, start: date, end: date
    ) -> bytes:
        """Tải file Excel đủ thông số cho cả khoảng ngày (máy chủ tạo, có thể ~1 phút)."""
        if not self.token:
            await self.async_login()
        technician = self._account_type == ACCOUNT_TYPE_TECHNICIAN
        params = {
            "MemberID": (self._customer_member_id if technician else None)
            or self._member_id,
            "SDate": start.isoformat(),
            "EDate": end.isoformat(),
            "GoodsID": goods_id,
        }
        url = f"{SERVICE_V2_URL if technician else BASE_V2_URL}/Excel/hybridStatusExcel_v1"
        try:
            async with self._session.get(
                url,
                params={**params, "sign": generate_sign(params)},
                headers={"Authorization": self.token or ""},
                timeout=aiohttp.ClientTimeout(total=240),
            ) as resp:
                # Không đưa err gốc ra ngoài: URL trong đó chứa tên tài khoản
                if resp.status != 200:
                    raise SenergyApiError(f"máy chủ trả HTTP {resp.status}")
                content = await resp.read()
        except TimeoutError as err:
            raise SenergyApiError("máy chủ quá lâu không trả lời") from err
        except aiohttp.ClientError as err:
            raise SenergyApiError(f"lỗi kết nối {type(err).__name__}") from err
        if not content.startswith(b"PK"):
            raise SenergyApiError("phản hồi không phải file Excel")
        return content

    async def _post_setting(
        self, endpoint: str, goods_id: str, registers: Any = None
    ) -> Any:
        """Gọi nhóm lệnh cài đặt từ xa bằng tài khoản kỹ thuật viên."""
        params: dict[str, Any] = {
            "Operator": self._member_id,
            "GoodsID": goods_id,
            "pageFlage": 1,
        }
        if registers is not None:
            params["ModbusArr"] = json.dumps(registers, separators=(",", ":"))
        try:
            return await self._post_raw(f"{SERVICE_IOT_URL}/{endpoint}", params)
        except TimeoutError as err:
            raise SenergyApiError("Máy chủ không trả lời lệnh cài đặt") from err

    async def async_get_settings(
        self, goods_id: str, registers: tuple[str, ...]
    ) -> dict[str, str]:
        """Đọc giá trị cài đặt máy chủ đang lưu (không gửi lệnh tới biến tần)."""
        data = await self._post_setting("getDeviceShadow_v2", goods_id, list(registers))
        if not isinstance(data, list):
            raise SenergyApiError("Phản hồi cài đặt không đúng định dạng")
        return _merge_registers(data)

    async def async_request_settings(
        self, goods_id: str, registers: tuple[str, ...]
    ) -> None:
        """Yêu cầu biến tần gửi lại giá trị cài đặt lên máy chủ."""
        data = await self._post_setting("readDeviceShadow", goods_id, list(registers))
        if not isinstance(data, dict) or data.get("status") is not True:
            raise SenergyApiError("Máy chủ từ chối yêu cầu đọc cài đặt")

    async def async_write_settings(
        self, goods_id: str, values: dict[str, str]
    ) -> None:
        """Gửi lệnh ghi. Máy chủ nhận lệnh chưa có nghĩa biến tần đã áp dụng."""
        data = await self._post_setting("setDeviceShadow", goods_id, values)
        if not isinstance(data, dict) or data.get("status") is not True:
            raise SenergyApiError("Máy chủ từ chối lệnh cài đặt")

    async def async_get_setting_status(
        self, goods_id: str
    ) -> tuple[bool, dict[str, str]]:
        """Trả (đã xong, {thanh ghi: "1" thành công | "2" không thành công})."""
        data = await self._post_setting("getDeviceShadowStatus_v2", goods_id)
        if not isinstance(data, dict):
            raise SenergyApiError("Phản hồi trạng thái cài đặt không đúng định dạng")
        return data.get("status") is True, _merge_registers(data.get("data"))


def _merge_registers(items: Any) -> dict[str, str]:
    """[{"2100": "0"}, {"214A": "25"}] -> {"2100": "0", "214A": "25"}."""
    result: dict[str, str] = {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            result.update({str(k): str(v) for k, v in item.items()})
    return result
