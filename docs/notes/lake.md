# Gom file nhỏ trong kho dữ liệu

Cứ 5 phút, Flink ghi vào mỗi bảng Iceberg một file mới, chỉ khoảng 10 KB. Mỗi đêm lúc 03:00, DAG `compact` gom chúng thành một file lớn. Xem ở http://airflow.localhost.

## Vì sao phải gom

Đo trên một bản sao của bảng `payments`, đọc hết bảng mất:

| Để không gom | Số file nhỏ | Thời gian đọc |
|---|---|---|
| Chưa có file nhỏ nào | 0 | 0,06 giây |
| Nửa ngày | 144 | 0,24 giây |
| Một tuần | 2.016 | 2,5 giây |
| Một tháng | 8.640 | 10,9 giây |

Số dòng gần như không đổi. Chậm là vì phải mở từng file. Gom 8.640 file mất 31 giây, sau đó đọc còn 0,14 giây.

## Mỗi đêm làm gì

Năm bảng mà Flink ghi, lần lượt từng bảng: `payments`, `card_1h`, `complaints`, `decisions`, `confirmations`.

1. Gom các file nhỏ thành một file lớn. Flink vẫn ghi bình thường trong lúc đó.
2. Đếm lại: số dòng đưa vào phải bằng số dòng lấy ra. Lệch thì dừng, báo đỏ, và không bỏ phiên bản nào.
3. Bỏ các phiên bản cũ hơn 7 ngày, nhưng luôn giữ 100 phiên bản mới nhất. Flink dựa vào đó để biết đã ghi tới đâu. Nếu máy tắt vài tuần mà bỏ hết thì Flink có thể ghi trùng khi bật lại.

File cũ chưa biến mất khỏi S3 ngay. Chúng nằm lại thêm khoảng một tuần, tới khi chính lần gom đó cũng quá 7 ngày.

## Bỏ phiên bản cũ thì có dựng lại được model cũ không

Project chứng khoán dùng DVC để trả lời câu: *model version 5 đã học đúng những dòng nào?* Ở đây Iceberg cho xem lại bảng của một thời điểm trước, nhưng chỉ trong 7 ngày.

Vậy nên `nightly` không dựa vào đó. Bước `gather` chép đúng hai bảng đã dùng, một để học và một để thi, vào `s3://fraud-lake/nightly/<đêm>/`. DAG `compact` không đụng tới thư mục này. Một năm sau vẫn lấy ra train lại được đúng model đó.

Nguyên tắc chung: **bảng đang chạy thì được phép dọn, còn dữ liệu đã dùng để train thì phải đóng băng thành một bản riêng.**

## Khi có ô đỏ

Bấm vào ô, tab Logs.

| Trong log | Nghĩa là gì | Làm gì |
|---|---|---|
| `CommitFailedException` | Có chương trình khác ghi liên tục vào bảng, nên gom xong mà không nộp được | Không mất gì. Airflow tự thử lại một lần, sau đó thì bấm Clear |
| `Rewrite added … rows and deleted …` | Gom xong bị lệch số dòng | Đừng Clear. Các phiên bản cũ vẫn còn nguyên, dùng chúng để quay lại |

## Đã kiểm tra

- Gom trong lúc một chương trình khác ghi vào bảng mỗi giây một lần, dày hơn Flink 300 lần: không mất, không trùng dòng nào.
- Ghi dồn dập 8 lần mỗi giây: chương trình bỏ cuộc và báo lỗi, bảng vẫn nguyên.
- Lần chạy thật đầu tiên, 01/01/2027: năm bảng có từ 26 đến 133 file, còn mỗi bảng một file, số dòng không đổi.
- Ngay sau lần đó, giết cả hai job Flink: chúng chạy tiếp và ghi tiếp, 1.246.641 giao dịch không thiếu, không trùng.
