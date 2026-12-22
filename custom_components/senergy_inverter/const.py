"""Hằng số cho Senergy Cloud Inverter integration."""

DOMAIN = "senergy_inverter"

# Cổng tài khoản thành viên (www.cloudinverter.net)
BASE_URL = (
    "https://www.cloudinverter.net/dist/server/api/CodeIgniter/"
    "index.php/Senergytec/web/v2/Inverterapi"
)

# Cổng tài khoản kỹ thuật viên (service.cloudinverter.net)
BASE_V2_URL = "https://www.cloudinverter.net/dist/server/api/CodeIgniter/index.php/v2"
SERVICE_V2_URL = "https://service.cloudinverter.net/API/CodeIgniter/index.php/v2"
SERVICE_INVERTER_URL = (
    "https://service.cloudinverter.net/API/CodeIgniter/"
    "index.php/Senergytec/web/v2/Inverterapi"
)

CONF_ACCOUNT_TYPE = "account_type"
CONF_MEMBER_ID = "member_id"
CONF_PASSWORD = "password"
CONF_CUSTOMER_MEMBER_ID = "customer_member_id"
CONF_LOGIN_SIGN = "login_sign"
CONF_GOODS_ID = "goods_id"
CONF_DATA_SIGN = "data_sign"
CONF_DEVICE_NAME = "device_name"

ACCOUNT_TYPE_MEMBER = "member"
ACCOUNT_TYPE_TECHNICIAN = "technician"

# Biến tần thêm vào dưới entry tài khoản kỹ thuật viên
SUBENTRY_TYPE_INVERTER = "inverter"

DEFAULT_SCAN_INTERVAL = 60  # giây

# Service xuất lịch sử
SERVICE_EXPORT_HISTORY = "export_history"
ATTR_DEVICE_ID = "device_id"
ATTR_START_DATE = "start_date"
ATTR_END_DATE = "end_date"
ATTR_INCLUDE_DATA = "include_data"
MAX_HISTORY_DAYS = 7
EXPORT_DIR = "senergy_export"  # trong thư mục cấu hình HA (không phải www/)
