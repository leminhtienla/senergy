# Senergy Cloud Inverter – Custom Component cho Home Assistant

Integration này đọc dữ liệu realtime từ biến tần Senergy thông qua cổng
`cloudinverter.net` (Senergytec) và hiển thị dưới dạng 69 sensor trong Home
Assistant: công suất AC, sản lượng hôm nay/tổng, điện áp/tần số lưới,
công suất tải, pin (SOC, SOH, công suất & điện năng sạc/xả), EPS, nhiệt độ,
tỷ lệ tự dùng, phiên bản firmware...

## Tính năng chính (từ v0.3.0)

- **Hỗ trợ cả 2 loại tài khoản:**
  - **Tài khoản thành viên** (`www.cloudinverter.net`): nhập `MemberID` + `Password` → chọn biến tần từ danh sách.
  - **Tài khoản kỹ thuật viên** (`service.cloudinverter.net`): nhập `MemberID` + `Password` kỹ thuật viên **một lần**, sau đó thêm biến tần của từng khách hàng bất kỳ lúc nào.
- **Tự sinh tham số `sign`:** không cần mở DevTools/F12 bắt `login_sign` hay `data_sign`.
- **Tự đăng nhập lại** khi token hết hạn; có bước **Cấu hình lại** (Reconfigure) để đổi mật khẩu mà không mất lịch sử sensor.
- **Tương thích ngược** với các entry đã cấu hình từ bản v0.2.x.

## Cài đặt qua HACS

1. HACS → Integrations → menu 3 chấm → **Custom repositories** → thêm
   URL `https://github.com/leminhtienla/senergy`, loại **Integration**.
2. Tìm **Senergy Cloud Inverter** → Download → **khởi động lại Home Assistant hoàn toàn**.
3. Settings → Devices & Services → **Add integration** → tìm **Senergy Cloud Inverter**:
   - Chọn loại tài khoản (**Thành viên** hoặc **Kỹ thuật viên**), nhập `MemberID` và `Mật khẩu`.
   - Thành viên: chọn biến tần muốn theo dõi và đặt tên hiển thị (để trống sẽ lấy tên trên cloud).
   - Kỹ thuật viên: tài khoản được lưu ngay. Mở trang **Senergy Cloud Inverter**, ở dòng tài khoản bấm **Thêm biến tần** → chọn khách hàng → chọn biến tần. Lặp lại cho từng thiết bị.

> Tài khoản thành viên có nhiều biến tần: bấm **Add integration** thêm lần nữa cho từng biến tần.

## Cài đặt biến tần từ Home Assistant (từ v0.5.0)

Cần có một tài khoản kỹ thuật viên đã thêm vào integration. Mỗi biến tần có thêm
5 entity, **mặc định tắt**: mở trang thiết bị → bật từng entity cần dùng.

| Entity | Ghi chú |
|---|---|
| Chế độ làm việc | Tự dùng, Ưu tiên bán điện, Dự phòng (Backup) |
| SOC ngưng xả khi hòa lưới | %, tối đa 90, không thấp hơn SOC kết thúc xả đang đặt |
| Ưu tiên PV khi dự phòng | Sạc pin trước hoặc cấp tải trước |
| Sạc pin từ lưới | Bật/tắt |
| Đọc lại cài đặt | Bấm sau khi đổi trên màn hình biến tần hoặc app |

Mỗi lần đổi mất khoảng 15–20 giây vì phải chờ biến tần xác nhận. Đây là lệnh thật
tới biến tần: chỉ dùng với thiết bị mình quản lý, và tránh automation đổi liên tục.

## Xuất lịch sử 7 ngày (từ v0.4.0)

Vào **Developer Tools → Actions**, chọn **Senergy Cloud Inverter: Xuất lịch sử**,
hoặc gọi trong script/automation:

```yaml
action: senergy_inverter.export_history
data:
  device_id: <chọn biến tần trong giao diện>
  start_date: "2026-01-01"   # bỏ trống: lùi 6 ngày so với ngày cuối
  end_date: "2026-01-07"     # bỏ trống: hôm nay
response_variable: lich_su
```

- File CSV (UTF-8, dấu phẩy) nằm trong `/config/senergy_export/`, mỗi dòng 1 phút,
  mỗi thông số một cột số: công suất PV/tải/lưới/pin, điện áp và dòng từng chuỗi PV
  và từng pha, tần số, nhiệt độ, SOC, SOH, các bộ đếm kWh ngày và lũy kế.
- File `.json` cùng tên mô tả ý nghĩa, đơn vị từng cột; đưa cả hai file cho công cụ
  phân tích (AI, Python, Excel). Gọi lại cùng khoảng ngày sẽ ghi đè file cũ.
- Lần gọi 7 ngày có thể mất 1–2 phút vì máy chủ phải tạo dữ liệu.
- Tối đa 7 ngày mỗi lần; máy chủ chỉ trả từng ngày nên integration gọi lần lượt.
- Các số `*_kwh` trong phản hồi là ước tính cộng dồn từ công suất từng phút, có thể
  lệch với công tơ của biến tần.

## Cấu hình lại & chu kỳ cập nhật

- Đổi mật khẩu hoặc đổi tên thiết bị: **Settings → Devices & Services → Senergy Cloud Inverter → menu 3 chấm → Cấu hình lại (Reconfigure)**.
- Chu kỳ polling mặc định 60 giây (`DEFAULT_SCAN_INTERVAL` trong `const.py`).
- 27 sensor chẩn đoán/ít dùng được tắt mặc định; có thể bật từng sensor trong trang thiết bị của HA mà không cần sửa code.
