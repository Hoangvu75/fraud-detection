# API quyết định: trả lời một lần quẹt thẻ

Đang chạy từ 01/01/2027 ở <http://decision.localhost>. Phần trên của trang là khách đang quẹt, phần dưới cho bạn quẹt thử và xem từng bước. Lần quẹt thử không được ghi lại.

## Một lần quẹt đi qua đâu

Ví dụ thẻ c01901, lần quẹt thứ 5, số tiền 135.000 đ:

1. **Mở sổ.** Đọc DynamoDB: thẻ này đã quẹt 4 lần, tổng 4.048.000 đ trong 1 giờ qua. Cùng lúc đó đọc thói quen 30 ngày của thẻ: mức tiêu trung bình và các cửa hàng quen. Đợi tối đa 50 ms.
2. **Số có quá 1 giờ không?** Còn mới thì giữ, quá 1 giờ thì coi như 0.
3. **Cộng lần quẹt này:** 5 lần, tổng 4.183.000 đ. So với thói quen: gấp mấy lần mức thường ngày, chỗ quen hay chỗ lạ.
4. **Hỏi model** ở SageMaker Endpoint: 0,2048. Đợi tối đa 50 ms.
5. **So với hai ngưỡng** 0,0198 và 0,2771: nằm giữa, nên hỏi chủ thẻ.

Bước 2 và 3 dùng đúng công thức lúc học, xem [skew.md](skew.md). API luôn gửi đủ năm số kèm tên. Mỗi model chỉ lấy những số nó đã học: bản 1 lấy ba số đầu. Vì sao có hai số mới: [habits.md](habits.md).

Điểm trên 0,2771 thì chặn. Nhưng trung bình cứ 20 lần như vậy, API chọn ngẫu nhiên 1 lần để hỏi thay vì chặn, và trang ghi **Hỏi (đáng lẽ chặn)**. Lý do: [blind.md](blind.md). Quẹt thử thì không có việc này.

## Model chết thì sao

Bạn đã chọn (01/01/2027): dùng luật tay. Hỏi chủ thẻ khi số tiền trên 2.000.000 đ, hoặc khi đây là lần thứ 4 trở lên trong 1 giờ. Còn lại cho qua. Luật tay không bao giờ chặn.

Ước tính trên đề thi tháng 11, mỗi giờ model chết thì mất:

| Cách làm | Thiệt hại mỗi giờ |
|---|---|
| Model còn sống, để so | 1,5 triệu |
| **Luật tay** | **1,9 triệu** |
| Cho qua hết | 9 triệu |
| Chặn hết | 84 triệu |

Chết và trả lời chậm được coi như nhau, vì khách đứng ở quầy không phân biệt được. DynamoDB chết cũng dùng luật tay, nhưng lúc đó chỉ còn biết số tiền.

Muốn tự thử, chạy trong WSL rồi bấm lại các nút trên trang:

```sh
model=$(docker ps -q --filter name=sagemaker-endpoint)
docker stop $model    # model chết
docker start $model   # model sống lại
```

## Đã đo (01/01/2027, trên một laptop)

| Số lượt mỗi giây | Một nửa số khách chờ dưới | 99% khách chờ dưới | Số lượt phải dùng luật tay |
|---|---|---|---|
| 5 | 32 ms | 82 ms | 0 trên 25 |
| 20 | 28 ms | 86 ms | 2 trên 160 |
| 50 | 34 ms | 101 ms | 11 trên 300 |

Khách giả lập hiện quẹt khoảng 1 lượt mỗi 8 giây. Mỗi lần đo chỉ vài giây, nên con số 99% còn thô.

- Tắt model khi khách đang quẹt 20 lượt mỗi giây: không lượt nào lỗi, luật tay trả lời trong khoảng 60 ms.
- Laptop bận việc khác thì thỉnh thoảng model trả lời quá 50 ms, và trang ghi "Model không trả lời kịp".
- Hỏi API 400 tổ hợp rồi so với điểm tự tính từ file model: 394 lượt do model trả lời đều trùng tuyệt đối, 6 lượt còn lại dùng luật tay.

## Đổi model

Sửa khối `model` trong `platform/decision/values.yaml` của repo `fraud-detection-gitops`: số bản, file, và hai ngưỡng. Ba thứ này đi cùng nhau, vì ngưỡng được chọn cho đúng một bản model.

Merge xong, endpoint mới được dựng bên cạnh endpoint cũ. Tên của nó gồm số bản model và 7 ký tự đầu của commit đã tạo image, vì SageMaker không sửa được một model đang có. API chỉ chuyển sang khi model mới đã trả lời được, rồi endpoint cũ mới bị xoá. Muốn quay lại bản trước thì revert pull request đó.

## Sau khi trả lời

Khách nhận câu trả lời trước, API ghi lại sau. Ghi vào ba topic của Kafka, rồi Flink cất vào S3 mỗi 5 phút:

| Topic | Ghi gì |
|---|---|
| `payments` | Từng lần quẹt, **kể cả lần bị chặn**. Lúc học, model đếm mọi lần quẹt, nên giờ cũng phải đếm như vậy |
| `decisions` | Câu trả lời, kèm đúng những số model đã nhìn thấy, điểm, bản model, hai ngưỡng, và mức hỏi thay vì chặn |
| `confirmations` | Chủ thẻ có xác nhận không |

Khi bị hỏi, khách giả lập trả lời sau 5 đến 40 giây. Khách thật xác nhận 95%, kẻ trộm qua được 10%: đúng các giả định đã dùng khi chọn ngưỡng. Quá 5 phút không trả lời thì trang tính là không xác nhận.

Khoản trộm không đi qua thì không ai mất tiền, nên không có khiếu nại. Vì vậy lần bị chặn không có đáp án để học, xem cách chữa ở [blind.md](blind.md).

Máy tắt hoặc API không trả lời được thì lần quẹt vẫn đi qua và vào thẳng `payments`, không có dòng nào trong `decisions`. Mạng thẻ ngoài đời cũng làm vậy khi không gọi được ngân hàng.

Xem trong DBX, `S3: Iceberg`:

```sql
select d.decided_at, d.card_id, d.amount, d.payments_now, d.times_usual, d.known_shop, d.points, d.answer, c.confirmed
from fraud.decisions d left join fraud.confirmations c using (payment_id)
where d.answer <> 'pass'
order by d.decided_at desc
limit 20
```

## Đã kiểm tra

- Với một Kafka tạm, ép 300 lần quẹt vào một phút, khởi động lại cả API lẫn bộ giả lập giữa chừng: đủ 300 lần, không trùng. 51 khiếu nại, đúng bằng số khoản trộm đã lọt qua.
- Trên hệ thống thật: số mà API đưa cho model bằng đúng số mà lúc học sẽ tính ra, với mọi quyết định đã so.
