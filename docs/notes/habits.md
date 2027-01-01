# Chuông reo rồi thì làm gì: cho model biết thêm

[Hai chuông](early.md) chỉ báo rằng kẻ gian đang đông lên. Ghi chú này kể việc ta làm sau khi nghe chuông, với đợt trộm tháng 12 giả lập.

## Nhìn vào những vụ lọt

Thẻ c00167 bị máy đọc trộm chép lại. Model bản 1 chấm hai lần quẹt của thẻ này:

| | Số tiền | Ai quẹt | Điểm |
|---|---|---|---|
| 19/12 | 694.000 đ | Kẻ gian | 0,007 |
| 21/12 | 2.204.000 đ | Chủ thẻ | 0,009 |

Model thấy chủ thẻ đáng nghi hơn kẻ gian. Nó chỉ nhìn 1 giờ vừa qua, mà trong 1 giờ đó cả hai lần đều là lần quẹt đầu tiên.

Mở lịch sử 30 ngày của thẻ thì khác hẳn. Khách thật quẹt ở cửa hàng quen 73 trên 100 lần, thẻ bị chép chỉ 7 trên 100. Model không hỏng, nó **thiếu thông tin**.

## Ba cách đã đo

Thiệt hại mỗi ngày, trên những tuần mà model chưa từng thấy:

| | Đợt trộm tháng 2 | Tháng 3 yên | Khách thật bị hỏi mỗi ngày |
|---|---|---|---|
| Không làm gì | 49 triệu | 35 triệu | 470 |
| Hỏi nhiều hơn: ngưỡng 0,008 thay vì 0,0198 | 50 triệu | 44 triệu | 1.700 |
| Hỏi thêm người từng ghé cửa hàng mà nhiều thẻ bị trộm cùng ghé | 47 triệu | 39 triệu | 900 đến 1.100 |
| **Cho model biết thêm hai điều** | **43 triệu** | **33 triệu** | **400** |

Hai cách giữa nhìn rất tốt khi đo trên đúng đợt tháng 12: đỡ 9% và 15%. Nhưng mức hỏi được chọn sau khi đã nhìn đợt đó. Giữ nguyên mức rồi đo sang đợt khác thì gần như hết lợi. **Đo trên đúng dữ liệu đã dùng để chọn thì con số nào cũng đẹp.**

## Hai feature mới

| Feature | Nghĩa | Ví dụ |
|---|---|---|
| `times_usual` | Số tiền này gấp mấy lần mức trung bình của thẻ trong 30 ngày | 2,65: gấp hơn hai lần rưỡi ngày thường |
| `known_shop` | Trong 30 ngày qua thẻ đã quẹt ở cửa hàng này chưa | 1: chỗ quen, 0: chỗ lạ |

Ba feature cũ trả lời "1 giờ qua có gì lạ không". Hai feature mới trả lời "có giống chủ thẻ này không".

Trên đề thi của đêm 02/01 (giao dịch từ 04/11 đến 03/12), model học với năm feature làm mất 928 triệu, bản 1 làm mất 1.063 triệu: đỡ 12,6%. Mức cần để thay model là 3%.

## Đếm liên tục và đếm mỗi đêm

| | Số đếm 1 giờ | Thói quen 30 ngày |
|---|---|---|
| Thay đổi | Từng phút | Chậm, trễ một ngày cũng không sao |
| Ai tính | Flink, ngay sau mỗi lần quẹt | Airflow, DAG `habits`, mỗi đêm 00:15 |
| Tên trong Feast | `card_1h` | `card_30d` |
| Lịch sử để học | S3 | S3 |
| Số mới nhất để trả lời | DynamoDB | DynamoDB |

Tính thói quen bằng Flink cũng được, nhưng nó phải nhớ 30 ngày giao dịch của mọi thẻ. Một việc mỗi đêm đơn giản hơn nhiều mà model không kém đi.

DAG `habits` có hai bước:

1. `count`: đếm 30 ngày vừa qua của từng thẻ, cất vào bảng `fraud.card_30d`. Máy tắt mấy đêm thì nó tự bù các đêm thiếu.
2. `copy`: nhờ Feast chép đêm mới nhất sang DynamoDB. Từ trong nghề là **materialize**.

## Bốn cái bẫy

**Đếm từ đầu tới giờ.** Bản thử đầu tiên đếm "thẻ đã tới cửa hàng này mấy lần từ trước tới nay". Đợt tháng 2 rất đẹp, tới tháng 3 thì tệ hơn bản 1 từ 40% đến 50%. Con số đó cứ lớn dần theo thời gian, nên tháng 3 không còn giống lúc học. Đếm trong 30 ngày gần nhất thì tháng nào cũng như tháng nào.

**Lúc học biết sớm hơn lúc trả lời.** DAG chạy lúc 00:15, nên lần quẹt lúc 00:10 vẫn được chấm bằng thói quen của đêm trước. Mỗi dòng trong bảng vì vậy có cột `known_at`: lúc nào ta mới biết số này. Khi lập bảng học, Feast chỉ lấy số có `known_at` trước lần quẹt. Đây là lỗi [skew](skew.md) ở dạng khác.

**DAG đêm bị hỏng.** Thói quen quá 3 ngày thì coi như không có. Khi đó `times_usual` để trống và `known_shop` là 0. Đã đo trường hợp xấu nhất, mọi thẻ đều không có thói quen: thiệt hại cao hơn bản 1 từ 9% đến 12%. Tệ hơn bình thường, nhưng không sập. `check` của `nightly` dừng nếu một ngày có hơn 20% lần quẹt thiếu thói quen.

**Học thêm trong bộ nhớ có hạn.** Danh sách cửa hàng của từng thẻ rất nặng, nên lúc lập bảng học ta hỏi Feast từng phần 100.000 giao dịch. Bộ nhớ đứng ở khoảng 1,5 GB, cả khi dữ liệu dài gấp ba.

## Nó không bắt được hết

- Trong 100 lần quẹt của thẻ bị chép, số lần bị hỏi hoặc chặn tăng từ 29 lên 42. Lần quẹt 694.000 đ ở trên được 0,015 điểm, vẫn dưới ngưỡng một chút.
- Trong bộ giả lập, thẻ chép luôn bị đem quẹt ở thành phố khác hoặc trên mạng. Ngoài đời kẻ gian có thể khôn hơn, nên phần lợi có thể nhỏ hơn.
- Lần quẹt của kẻ gian cũng được tính vào thói quen của thẻ. Đã đo cùng với điều đó.
