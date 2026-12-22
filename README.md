# Senergy Cloud Inverter – Custom Component cho Home Assistant

Integration này đọc dữ liệu realtime từ biến tần Senergy thông qua cổng
`cloudinverter.net` (Senergytec) và hiển thị dưới dạng 69 sensor trong Home
Assistant: công suất AC, sản lượng hôm nay/tổng, điện áp/tần số lưới,
công suất tải, pin (SOC, SOH, công suất & điện năng sạc/xả), EPS, nhiệt độ,
tỷ lệ tự dùng, phiên bản firmware...

## Tính năng chính (từ v0.3.0)

- **Hỗ trợ cả 2 loại tài khoản:**
  - **Tài khoản thành viên** (`www.cloudinverter.net`): nhập `MemberID` + `Password` → chọn biến tần từ danh sách.
  - **Tài khoản kỹ thuật viên** (`service.cloudinverter.net`): nhập `MemberID` + `Password` kỹ thuật viên → chọn khách hàng → chọn biến tần của khách (mỗi biến tần là 1 entry riêng trong HA).
- **Tự sinh tham số `sign`:** không cần mở DevTools/F12 bắt `login_sign` hay `data_sign`.
- **Tự đăng nhập lại** khi token hết hạn; có bước **Cấu hình lại** (Reconfigure) để đổi mật khẩu mà không mất lịch sử sensor.
- **Tương thích ngược** với các entry đã cấu hình từ bản v0.2.x.

## Cài đặt qua HACS

1. HACS → Integrations → menu 3 chấm → **Custom repositories** → thêm
   URL `https://github.com/leminhtienla/senergy`, loại **Integration**.
2. Tìm **Senergy Cloud Inverter** → Download → **khởi động lại Home Assistant hoàn toàn**.
3. Settings → Devices & Services → **Add integration** → tìm **Senergy Cloud Inverter**:
   - Chọn loại tài khoản (**Thành viên** hoặc **Kỹ thuật viên**), nhập `MemberID` và `Mật khẩu`.
   - Nếu là kỹ thuật viên: chọn khách hàng trong danh sách.
   - Chọn biến tần muốn theo dõi và đặt tên hiển thị (để trống sẽ lấy tên trạm/biến tần).

> Nếu muốn theo dõi nhiều biến tần, bấm **Add integration** thêm lần nữa cho từng biến tần.

## Cấu hình lại & chu kỳ cập nhật

- Đổi mật khẩu hoặc đổi tên thiết bị: **Settings → Devices & Services → Senergy Cloud Inverter → menu 3 chấm → Cấu hình lại (Reconfigure)**.
- Chu kỳ polling mặc định 60 giây (`DEFAULT_SCAN_INTERVAL` trong `const.py`).
- 27 sensor chẩn đoán/ít dùng được tắt mặc định; có thể bật từng sensor trong trang thiết bị của HA mà không cần sửa code.
