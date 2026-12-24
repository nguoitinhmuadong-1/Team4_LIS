# WoodPlan DSS

Bản triển khai thử từ giao diện V62. Cần Python 3.12, HTTPS và PostgreSQL. Không dùng GitHub Pages cho backend.

## Khởi chạy

1. Cài đặt bằng `pip install -r requirements.txt`.
2. Đặt `DATABASE_URL` trong môi trường máy chủ. Đặt mật khẩu riêng từ 12 ký tự cho `WP_OWNER`, `WP_PLANNER`, `WP_WORKER`, `WP_TECHNICAL` tương ứng với tên đăng nhập owner, planner, worker, technical. Khi chuyển tài khoản cũ có thể dùng riêng `WP_LOGIN_HASHES` theo đúng thứ tự vai trò. Không đưa các giá trị bí mật vào Git.
3. Chạy `uvicorn app:app --host 0.0.0.0 --port 8000` sau proxy HTTPS. Kiểm tra /health. Trên Render dùng cổng $PORT.
4. Lần đầu hệ thống tạo bảng và nạp WoodPlan_Dataset.json gồm 31 máy, 4 sản phẩm, 60 lựa chọn công đoạn/máy, chưa có đơn. Khởi động lại không ghi đè dữ liệu.

## Phạm vi

- PostgreSQL lưu trạng thái xưởng dạng JSON có phiên bản, phiên đăng nhập và nhật ký trường thay đổi. Các tab kiểm tra thay đổi mỗi 12 giây khi mở trang. Nếu hai người cùng sửa một phiên bản, lần lưu sau bị từ chối để tránh ghi đè. Hãy kiểm tra và nhập lại thay đổi.
- Giao diện tạo các phương án theo ca, lô chuyển, bảo trì, thời lượng, lịch đã duyệt và tiến độ. Khi tạo lịch nháp, solver.py dùng OR-Tools CP-SAT chọn máy theo từng công đoạn, bảo đảm không trùng khoảng máy và đúng thứ tự lô mới. Giữ ưu tiên hiện có, giảm thời điểm kết thúc từng bước, hòa thì ưu tiên thứ tự quy trình. Không khẳng định tối ưu toàn bộ xưởng. Kiểm tra hạn khi nhập đơn vẫn là ước tính tại trình duyệt.
- Đây là bản thử nghiệm nội bộ. Phân quyền ghi theo nhóm trường, toàn bộ trạng thái xưởng được gửi cho các tài khoản đã đăng nhập. Chưa có xác thực đầy đủ mọi quy tắc nghiệp vụ trên máy chủ. Chỉ sử dụng với tài khoản tin cậy và dữ liệu thử. Không nhập dữ liệu nhạy cảm.
