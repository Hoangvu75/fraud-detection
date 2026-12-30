# Phase 0: chạy thử từng công cụ

Làm ngày 2026-12-30, trên Floci chạy trong WSL. Dữ liệu là 3.773 giao dịch bịa, nên mọi điểm số ở đây không có ý nghĩa gì về gian lận.

## Kết quả

| Thử | Kết quả |
|---|---|
| Flink đọc Kafka, đếm số lần mua trong 1 giờ của từng thẻ | Chạy. Thẻ A mua 10 lần thì ra đúng 1, 2, 3, … 10 |
| Flink ghi mọi giao dịch vào Iceberg trên S3 | Chạy |
| Cùng câu SQL đó, chạy trên lịch sử thay vì Kafka | Chạy, khớp 3.772 trên 3.772 giao dịch, cả số lần lẫn số tiền |
| Đẩy feature qua Feast vào DynamoDB rồi hỏi lại | Chạy, một lần hỏi mất khoảng 1,7 ms (số ở giữa) |
| Train và mở endpoint bằng SageMaker | Chạy |
| Một DAG Airflow gọi SageMaker train | Chạy, cả hai task thành công |
| Tắt hết rồi bật lại | Dữ liệu còn đủ, mọi thứ tự lên. Riêng Flink có lỗi, xem bên dưới |

## RAM

| Thứ | GB |
|---|---|
| Flink, một ứng dụng | 1,7 |
| Airflow và database của nó | 1,2 |
| Floci | 1,1 đến 1,5 |
| Kafka | 0,1 |
| Endpoint | 0,1 |
| **Tổng** | **khoảng 4,4** trên 17,6 của WSL |

Mỗi ứng dụng Flink thêm vào tốn thêm khoảng 1,3 đến 1,7 GB. Vì vậy nên gom nhiều câu SQL vào một ứng dụng.

## Những chỗ khác với tài liệu

- **Bản Floci chính thức (2.7.0) không nhận Airflow 3**, dù tài liệu nói có. Bản build hằng đêm ngày 2026-12-27 thì nhận, nên project ghim bản hằng đêm. Từ chiều cùng ngày là bản 2026-12-29.
- Flink cần một lớp nhỏ thay cho Hadoop thì mới mở được Iceberg (`NoHadoop.java`).
- PyArrow không đọc biến `AWS_ENDPOINT_URL`. Nếu không khai địa chỉ Floci cho nó, nó gọi sang AWS thật và bị từ chối.
- Trên Floci, `/opt/ml/model` và `/opt/ml/output` chưa có sẵn, nên code train tự tạo.

## Việc để lại cho Phase 3

**Flink khởi động lại thì đọc Kafka từ đầu.** Sau khi tắt và bật, kho có 7.546 dòng cho 3.773 giao dịch, tức mỗi giao dịch nằm hai lần. Train trên đó thì mọi phép đếm đều gấp đôi. Flink có lưu lại chỗ đang làm dở (checkpoint), nhưng Floci không dùng nó khi bật lại.

Hướng xử lý: ghi vào kho theo mã giao dịch, để ghi lần hai chỉ đè lên lần một, và cho Flink khởi động từ checkpoint.

## Mở các trang web

| Trang | Lệnh, chạy trong WSL tại repo fraud-detection-terraform |
|---|---|
| Flink, http://localhost:8081 | `./floci/flink.sh` |
| Airflow, http://localhost:8700 | `./floci/airflow.sh`, tự đăng nhập và mở trang |
