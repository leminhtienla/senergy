# Changelog

## 0.5.0
- **Cài đặt biến tần từ Home Assistant** (cần có một tài khoản kỹ thuật viên đã
  thêm vào integration; dùng được cả cho biến tần thêm bằng tài khoản thành viên):
  - Chế độ làm việc: Tự dùng, Ưu tiên bán điện, Dự phòng (Backup).
  - SOC ngưng xả khi hòa lưới (%), giới hạn đến 90 % và không thấp hơn mức SOC
    kết thúc xả đang đặt trên biến tần.
  - Ưu tiên PV khi dự phòng, Sạc pin từ lưới, nút Đọc lại cài đặt.
- Năm entity này **mặc định tắt**; bật ở trang thiết bị cho từng biến tần. Khi
  chưa bật, integration không gọi lệnh cài đặt nào.
- Mỗi lần đổi đều chờ biến tần xác nhận (thường 15–20 giây) rồi đọc lại; không
  khớp thì báo lỗi. Giá trị không đổi thì không ghi.
- Không đổi sensor: số lượng vẫn 69 (27 tắt mặc định).

## 0.4.0
- **Tài khoản kỹ thuật viên chỉ nhập một lần:** entry nay chỉ giữ tài khoản;
  thêm từng biến tần bất kỳ lúc nào bằng nút **Thêm biến tần** (config subentry),
  không phải nhập lại mật khẩu. Đổi mật khẩu một chỗ áp dụng cho mọi biến tần.
  Một khách hàng lỗi không làm hỏng các khách hàng khác.
- Entry đã tạo từ các bản trước giữ nguyên, tiếp tục chạy như cũ.
- Thêm bước **đăng nhập lại** (reauth) khi mật khẩu bị đổi trên cloud.
- Yêu cầu Home Assistant 2026.2 trở lên.
- **Thêm service `senergy_inverter.export_history`:** lấy lịch sử từng phút với
  đủ thông số (công suất, điện áp, dòng, tần số, nhiệt độ, SOC/SOH, bộ đếm kWh),
  tối đa 7 ngày mỗi lần, thành một file CSV dạng số trong thư mục
  `senergy_export`, kèm file JSON mô tả từng cột để đưa vào công cụ phân tích.
- **Sửa đăng nhập lại khi token không còn hợp lệ:** máy chủ trả HTTP 404 (không
  phải 401) nên các bản trước không tự đăng nhập lại. Nay 401 và 404 đều đăng
  nhập lại một lần rồi thử lại, cho cả dữ liệu realtime lẫn lịch sử.
- Không đổi sensor: số lượng vẫn 69 (27 tắt mặc định).

## 0.3.1
- Sửa luồng tài khoản kỹ thuật viên: đổi endpoint liệt kê khách từ
  `v2/operationAes256/getpage` + `terminaluserinfo` sang `v2/operation/...`.
  Route `operationAes256/*` trả 404 "no permission" với `sign` tự sinh;
  route `operation/*` nhận đúng `sign` → đã kiểm live (getpage=200, liệt kê
  đủ 8 khách). Trước bản này, chọn khách trong luồng kỹ thuật viên luôn lỗi.

## 0.3.0
- **Hỗ trợ tài khoản kỹ thuật viên (`service.cloudinverter.net`):** chỉ cần
  nhập `MemberID` + `Password` tài khoản kỹ thuật viên → tự liệt kê toàn bộ
  khách hàng (`getpage` + `terminaluserinfo`) → chọn khách → tự liệt kê biến
  tần (`getEncryptPWD` + `UserLogin` + `GroupList` + `GroupDetailList`) → tạo
  entry cho từng biến tần (1 entry = 1 biến tần). Nếu khách đổi mật khẩu,
  integration tự lấy lại phiên khách mới khi đăng nhập lại.
- **Tự sinh tham số `sign` (AES-256-CBC):** bỏ hoàn toàn bước mở DevTools/F12
  bắt `login_sign` và `data_sign` cho cả tài khoản thành viên lẫn kỹ thuật viên.
- **Tự liệt kê biến tần cho tài khoản thành viên:** nhập `MemberID` + `Password`
  → chọn biến tần từ danh sách, không cần gõ tay `GoodsID`.
- **Cấu hình lại (reconfigure) đơn giản hơn:** chỉ cần nhập mật khẩu mới và tên
  thiết bị; `sign` tự sinh lại.
- **Tương thích ngược với v0.2.x:** các entry đã cài trước đó tiếp tục chạy bình
  thường, không đổi `unique_id` hay lịch sử sensor.
- Không đổi sensor: số lượng vẫn 69 (27 tắt mặc định).

## 0.2.2
- Thêm bước **Cấu hình lại** (reconfigure) vào config flow: đổi mật khẩu,
  `login_sign`, `data_sign` hoặc tên thiết bị mà không phải xoá và thêm
  lại integration. MemberID và GoodsID giữ nguyên (unique_id không đổi).
- Sửa `documentation` và `issue_tracker` trong `manifest.json` trỏ về
  `github.com/leminhtienla/senergy`; thêm `codeowners`.
- Thêm GitHub Actions: `validate.yml` (hassfest + HACS action),
  `release.yml` (tự đóng zip nội dung component và đính kèm vào release).
  HACS vẫn cài từ mã nguồn của tag; zip chỉ là bản tải tay bổ sung.
- Không đổi sensor: số lượng vẫn 69 (27 tắt mặc định), map pin giữ nguyên
  (`toPbat`=công suất sạc W, `fromPbat`=công suất xả W; đã đối chiếu thêm
  nhiều mẫu V×I khớp gần tuyệt đối).

## 0.2.1
- Sửa sai công suất sạc/xả pin: `batChrg` / `batDischrg` là điện năng
  sạc/xả HÔM NAY (kWh), không phải công suất (W). Trước đây hai sensor
  "Công suất sạc/xả pin" hiển thị nhầm giá trị kWh với đơn vị W.
- "Công suất sạc pin" nay lấy từ `toPbat` (W), "Công suất xả pin" lấy từ
  `fromPbat` (W). Hai sensor `battery_power_from/to` trùng lặp đã bỏ.
- Thêm "Điện sạc vào pin hôm nay" và "Điện xả từ pin hôm nay" (kWh).
- Rút gọn `sensor.py` bằng hàm dựng sensor, giữ nguyên key/unique_id.

## 0.2.0
- Mở rộng từ 22 lên 69 sensor, map gần như toàn bộ field trả về từ
  `InverterDetailInfoNewone`: AC/DC theo từng string MPPT, EPS, máy
  phát điện, couple, pin (SOC/SOH/áp/dòng/nhiệt độ/sạc-xả), các phiên
  bản firmware/ESP32/CSB/Modbus, trạng thái BMS/DRM/Dry Contact...
- ~29 sensor ít dùng được set `entity_registry_enabled_default=False`
  (tắt sẵn), bật lại qua UI nếu cần.
- Thêm `sw_version` (firmware) vào Device Info.

## 0.1.0
- Phiên bản đầu tiên: config flow (MemberID/Password/login_sign/
  GoodsID/data_sign), tự đăng nhập lại khi token hết hạn, coordinator
  poll 60s, 22 sensor cơ bản (công suất, sản lượng, lưới, tải, pin,
  EPS, tỷ lệ tự dùng, wifi, trạng thái).
