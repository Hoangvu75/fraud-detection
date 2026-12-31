# Lúc học và lúc dùng phải nhìn thấy cùng một loại số

Tên tiếng Anh: training-serving skew. Đo ngày 31/12/2026, trước khi dựng API.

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
| Như dòng trên, và model học lại bằng đúng cách tính đó, ngưỡng rẻ nhất tính lại | 1.079 triệu |

Không có lỗi nào hiện ra: API vẫn chạy, model vẫn cho điểm, chỉ là điểm sai.

Phần còn chênh 28 triệu là vì số trong DynamoDB được đếm ở lần quẹt trước, nên có thể còn tính cả những lần đã quá 1 giờ. Muốn đúng tuyệt đối thì phải cất từng giao dịch của giờ vừa qua, chưa đáng làm.

Phép đo giả sử số mới có trong DynamoDB sau 10 giây (đo thật: trung vị 8,9 giây).
