# Cập nhật tính đúng của bằng chứng camera

Bản sửa được chuẩn bị trên máy code, chưa triển khai lên server.

## Phạm vi và ảnh hưởng

- Không đổi schema SQLite/PostgreSQL, không xóa dữ liệu hay clip cũ, không đổi cấu hình NVR, tài khoản hoặc NAS.
- Chỉ dùng clip được liên kết trực tiếp với sự kiện; ngừng mượn clip gần nhất và ngừng sinh clip thay thế trong các API xem/trích xuất/phân tích. Sự kiện không tồn tại trả 404; trích xuất thất bại trả 409.
- Clip mẫu/fallback đã nhận diện không được dùng như bằng chứng. Các clip tổng hợp cũ mang tên giống clip thật chưa thể tự nhận diện: cần rà soát riêng trên server, không tự động xóa.
- Thẻ tìm kiếm hiện “Điểm phù hợp (quy tắc)” và “Khớp quy tắc tìm kiếm”, không coi đây là AI xác minh video. Khi duyệt bằng bộ lọc, không hiện điểm số. API giữ trường similarity số cho kết quả tìm kiếm để tương thích; bổ sung score_type và verification_source. API sự kiện chưa có điểm trả similarity=null.
- Không suy ra Audio peak chỉ vì có bản ghi phân tích. Không mặc định mức âm 85 dB khi NVR không cung cấp AudioValue.
- Parser giữ JSON nhiều dòng, lưu raw_data và đánh dấu data_parse_error khi JSON không hợp lệ. metadata.data mới là đối tượng JSON khi parse thành công; dữ liệu cũ không được sửa hồi tố.
- Dashboard giới hạn gọi summary tối đa một lần/30 giây khi có sự kiện, chặn request chồng nhau và timeout 15 giây. Video preview dùng preload=none; chưa triển khai pipeline thumbnail.
- Hai file Compose mount prompt chỉ đọc vào /opt/cameraai-prompts và đặt biến CAMERAAI_COSMOS_PROMPTS_DIR.

## Trước khi cập nhật server

1. Ghi lại commit đang chạy, sao lưu database bằng cơ chế backup nhất quán của SQLite/PostgreSQL và giữ bản cấu hình đang dùng. Không chép database, .env, users hoặc storage từ máy code lên server.
2. Đưa các thay đổi mã nguồn và thư mục cosmos_code_base/prompts/profiles lên server qua quy trình Git hiện có. Nếu cập nhật thủ công, phải đưa đủ main.py, dahua_client.py, vss_search_engine.py, static/js/app.js và templates/search.html cùng nhau.
3. Xác định server đang chạy Compose ở thư mục gốc hay CameraAI; dùng đúng file hiện tại. Compose tùy chỉnh cần thêm mount và biến môi trường tương đương.

## Docker Compose tại thư mục gốc repository

```sh
docker compose config --quiet
docker compose up -d --build --no-deps camera-ai
docker compose logs --tail 100 camera-ai
docker compose exec camera-ai python -c "import os,pathlib; p=pathlib.Path(os.environ['CAMERAAI_COSMOS_PROMPTS_DIR'])/'comprehensive.txt'; print(p.is_file(),p.stat().st_size)"
```

Nếu dùng CameraAI/docker-compose.yml, chạy các lệnh từ thư mục CameraAI. Chỉ recreate dịch vụ camera-ai; không cần restart PostgreSQL hay zalo-bridge. Không dùng docker compose down -v.

Chạy native: cập nhật mã nguồn rồi khởi động lại tiến trình ứng dụng bằng cách server đang dùng; kiểm tra thư mục prompt tồn tại hoặc đặt CAMERAAI_COSMOS_PROMPTS_DIR đúng đường dẫn. Người dùng tải lại trang để nhận JavaScript mới.

## Kiểm tra sau cập nhật

- Đăng nhập và kiểm tra quyền xem kênh bằng tài khoản quản trị và tài khoản hạn chế.
- Mở một sự kiện có clip thật: video và âm thanh vẫn phát, phân tích dùng đúng clip.
- Mở sự kiện thiếu clip: thấy thông báo thiếu, không phát clip mẫu. Event ID không tồn tại trả 404.
- Tạo sự kiện NVR mới có JSON nhiều dòng: raw_data đầy đủ, data parse được; bản ghi phân tích đang chờ không tạo Audio peak.
- Xem tìm kiếm không từ khóa và có từ khóa; nhãn điểm quy tắc rõ ràng, không coi là độ tin cậy AI.
- Mở cấu hình prompt comprehensive: API trả 200 và có nội dung.
- Theo dõi log capture, worker, NAS và request summary trong thời gian có sự kiện thực tế.

Khởi động lại camera-ai làm ngắt ngắn phiên giao diện và listener; sự kiện trong khoảng dừng có thể không được nhận. Chọn thời gian phù hợp. Chưa kiểm thử trực tiếp trên NVR/NAS hay tải 32 kênh trong đợt sửa này.

## Hoàn tác

Khôi phục mã nguồn/Compose hoặc image của phiên bản trước, recreate riêng camera-ai. Không cần rollback schema. Không khôi phục đè toàn bộ database cũ vì có thể làm mất sự kiện phát sinh sau cập nhật.

HTTPS, CSP, lỗi bố cục/data-health và chuyển PostgreSQL/streaming chưa nằm trong bản sửa này; cần xác minh trên đúng môi trường server.

## Kiểm thử cục bộ

```sh
python -X utf8 -m unittest discover -s CameraAI/tests -p test_evidence_integrity.py
node --check CameraAI/static/js/app.js
node CameraAI/tests/test_camera_view.js
```

Test hồi quy tách hàm bằng AST để chạy logic thực mà không khởi tạo ứng dụng, listener, cấu hình hay dữ liệu vận hành. Đây chưa phải kiểm thử tích hợp toàn bộ server.

## Bổ sung: khung live đen và tab trình duyệt chờ tải

CameraView dùng ảnh MJPEG loading=lazy để stream không chặn document load. Trạng thái kết nối được hiển thị ngay; sau 15 giây chưa có frame sẽ hiện cảnh báo thay vì tự ẩn overlay. Timer của kênh cũ không được ghi đè trạng thái kênh mới. FFmpeg có giới hạn mở và đọc RTSP 5 giây mỗi lần, đồng thời giải phóng capture khi người xem ngắt kết nối. Nhiều cổng RTSP có thể được thử lần lượt nên tổng thời gian kết nối có thể dài hơn 5 giây.

Kiểm thử cục bộ xác nhận timeout parameters, giải phóng kết nối và hành vi thông báo trên frontend; chưa xác nhận tín hiệu NVR thực tế. Nếu vẫn chưa có hình sau cập nhật, chọn camera rồi thu log `docker compose logs --since 3m --tail 150 camera-ai` để kiểm tra trên máy chủ.
