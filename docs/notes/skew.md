# Lúc học và lúc dùng phải nhìn thấy cùng một loại số

Tên tiếng Anh: training-serving skew. Đo ngày 31/12/2026, trước khi dựng [API](decision.md).

## Hai chỗ lệch

Model đầu tiên học từ bảng `fraud.card_1h`. Lúc quẹt thẻ thật, API đọc số từ DynamoDB. Hai nơi đều do một câu SQL đếm ra, nhưng khác nhau ở **thời điểm nhìn**:

1. **Thiếu chính giao dịch đang xét.** Trong bảng để học, số đếm của mỗi giao dịch đã gồm chính nó. Lúc quẹt thẻ, API phải trả lời trước, Flink mới đếm sau, nên DynamoDB chưa có giao dịch này.
2. **Số cũ nằm lại.** DynamoDB giữ số của lần quẹt gần nhất. Không có lần quẹt mới thì không ai sửa nó. Trong tháng 11, 83% giao dịch gặp một con số đã cũ hơn 1 giờ.

## Hậu quả, trên đề thi tháng 11

Cùng model, cùng hai ngưỡng 0,0198 và 0,2676:

| Model nhận số nào | Tổng thiệt hại |
|---|---|
| Đúng như lúc học | 1.051 triệu |
| Số có sẵn trong DynamoDB, dùng nguyên | 4.479 triệu |
| Bỏ số cũ hơn 1 giờ, rồi cộng giao dịch đang xét | 1.116 triệu |
| Như dòng trên, và model học lại bằng đúng cách tính đó, ngưỡng rẻ nhất tính lại | **1.071 triệu** |

Không có lỗi nào hiện ra: API vẫn chạy, model vẫn cho điểm, chỉ là điểm sai.

Phần còn chênh 20 triệu là vì số trong DynamoDB được đếm ở lần quẹt trước, nên có thể còn tính cả những lần đã quá 1 giờ. Muốn đúng tuyệt đối thì phải cất từng giao dịch của giờ vừa qua, chưa đáng làm.

Phép đo giả sử số mới có trong DynamoDB sau 10 giây (đo thật: trung vị 8,9 giây).

## Cách chữa: một công thức, dùng ở cả hai nơi

Công thức nằm trong `features/card_now.py`, hàm `with_this_payment`:

- số trong kho đã quá 1 giờ, hoặc thẻ chưa từng quẹt: coi như 0
- `payments_now` = số lần trong kho + 1
- `amount_now` = tổng tiền trong kho + số tiền lần này
- `amount` = số tiền lần này
- `times_usual` = số tiền lần này chia cho mức trung bình 30 ngày của thẻ
- `known_shop` = 1 nếu cửa hàng này có trong danh sách 30 ngày của thẻ

Hai dòng cuối thêm ngày 01/01/2027, xem [habits.md](habits.md).

Hai lối vào, cùng một công thức:

| | Lúc học: `for_learning` | Lúc trả lời: `look_up` rồi `numbers` |
|---|---|---|
| Đọc từ | S3, qua Feast | DynamoDB, qua Feast |
| Nhìn vào lúc nào | 10 giây trước mỗi giao dịch cũ | Ngay bây giờ |
| Ai bỏ số quá 1 giờ | Feast tự bỏ | Code tự bỏ, vì Feast vẫn trả số hết hạn và chỉ đổi nhãn |

Đã thử ngày 31/12/2026: hỏi cùng lúc cả hai lối cho 696 thẻ, trong đó 394 thẻ vừa quẹt trong 80 phút. Chỉ 1 thẻ khác nhau, vì nó vừa quẹt xong và S3 chưa kịp ghi (5 phút ghi một lần). Đọc từ DynamoDB mất 4,5 ms (trung vị).
