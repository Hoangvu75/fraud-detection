# Chặn đúng thì mất đáp án

Từ 01/01/2027, 09:59, mọi lần quẹt đi qua API. Từ lúc đó, model làm đổi chính dữ liệu mà model sau sẽ học.

## Chuyện gì xảy ra

Ngân hàng biết một lần quẹt là gian lận nhờ **khiếu nại**: khách thấy mất tiền thì gọi điện. Không khiếu nại thì coi là khách thật.

Lấy thẻ c01901, 12 lần quẹt trộm trong 35 phút. Trước đây cả 12 lần đều lọt, nên có 12 khiếu nại, và model học được: "quẹt dồn dập là trộm". Giờ model chặn từ lần thứ 6. Bảy lần bị chặn không làm ai mất tiền, nên không ai khiếu nại.

Trong bảng dữ liệu, bảy lần đó trông y như bảy lần quẹt của khách thật.

## Nếu cứ thế mà học tiếp

Thử ngày 01/01/2027 với bộ giả lập. Cho model bản 1 quyết định cả tháng 11, bỏ khiếu nại của những khoản đã chặn được, rồi train model mới trên tháng 11:

| | Học với đủ đáp án | Học với đáp án còn sót lại |
|---|---|---|
| Số khoản trộm tháng 11 có khiếu nại | 2.286 | 779 |
| Điểm của lần quẹt thứ 8 trong một giờ | 0,83 | 0,0009 |
| Số khoản trộm tháng 12 bị chặn, trên 3.625 | 754 | 0 |

Model mới mù đúng chỗ model cũ giỏi nhất.

Đáng sợ hơn: chấm điểm cũng không phát hiện được, vì đề thi cũng thiếu đúng những khoản đó. Tổng thiệt hại tháng 12, mỗi model dùng cặp ngưỡng rẻ nhất của nó:

| Chấm bằng | Model bản 1 | Model mới |
|---|---|---|
| Đủ đáp án (chỉ bộ giả lập mới biết) | **1.661 triệu** | 2.673 triệu |
| Đáp án còn sót (ngân hàng thật chỉ có thế này) | 1.296 triệu | **1.250 triệu** |

Ngân hàng sẽ thấy model mới tốt hơn, và đưa nó lên thay.

Học chung tháng 9 (đủ đáp án) với tháng 11 (sót đáp án) thì đỡ hơn: chặn 443. Vẫn kém hơn nhiều so với 754.

## Cách chữa: cứ 20 lần đáng lẽ bị chặn thì hỏi 1 lần

Bạn chọn ngày 01/01/2027.

Mỗi khi model định chặn, API tung một con xúc xắc 20 mặt. 19 mặt thì chặn như cũ. 1 mặt thì **hỏi chủ thẻ** thay vì chặn. Lần được hỏi có đáp án:

| Chủ thẻ trả lời | Sau đó có khiếu nại không | Đáp án dùng để học |
|---|---|---|
| "Không phải tôi" | Không, vì tiền chưa mất | Trộm |
| "Đúng là tôi" | Không | Khách thật |
| "Đúng là tôi" | Có | Trộm. Khiếu nại thắng câu trả lời |
| Không trả lời | | Không biết, bỏ ra |

19 lần bị chặn thì bỏ ra khỏi dữ liệu học. Lần được hỏi **đại diện cho cả 20**, nên khi học và khi thi nó được tính 20 lần. Không nhân 20 thì model tưởng kiểu quẹt đó hiếm gấp 20 lần so với thật.

Xúc xắc phải ngẫu nhiên. Nếu chỉ hỏi những lần số tiền nhỏ cho an toàn, model sẽ không có đáp án nào về những lần số tiền lớn.

Kết quả tung được tính từ mã giao dịch, nên một lần quẹt gửi lại thì vẫn ra cùng câu trả lời.

## Tốn bao nhiêu, đáng không

Cho bộ giả lập sống sáu tháng, mỗi tháng thi một lần và đổi model nếu hơn 3%. Thiệt hại trung bình mỗi tháng, đã tính tiền của cách chữa:

| Cách làm | Thiệt hại mỗi tháng |
|---|---|
| Biết mọi đáp án (không có thật, để so) | 1.338 triệu |
| Không chữa | 1.800 triệu |
| Coi mọi lần bị chặn là trộm | 1.370 triệu |
| **Hỏi 1 trên 20** | **1.348 triệu** |
| Hỏi 1 trên 10 | 1.368 triệu |
| Hỏi 1 trên 5 | 1.407 triệu |
| Cho qua luôn 1 trên 20, không hỏi | 1.497 triệu |

Riêng việc hỏi 1 trên 20 tốn khoảng 13 triệu mỗi tháng: kẻ trộm vẫn có lúc qua được bước xác minh.

"Coi mọi lần bị chặn là trộm" trông cũng rẻ, nhưng có bẫy. Khách thật bị chặn nhầm cũng bị ghi là trộm, model sau thấy thế lại càng chặn. Thói quen của khách đổi đi thì model chặn nhầm mãi mà không bao giờ biết mình sai.

Các con số trên dựa vào hai giả định của bộ giả lập: kẻ trộm qua được xác minh 10%, khách thật xác nhận 95%.

## Cái gì canh chừng cách chữa này

Mỗi đêm `check` đếm số lần được hỏi thay vì bị chặn, và dừng nếu:

- con số đó ít hơn một nửa hoặc nhiều hơn gấp đôi mức 1 trên 20 (chỉ xét khi đáng lẽ phải có ít nhất 20 lần);
- số lần bị chặn mà không có ai đại diện vượt quá 5% số khoản trộm, ví dụ khi có người tắt xúc xắc.

Từ 01/01/2027, 09:59 tới lúc bật cách chữa, khoảng chục lần bị chặn không có đại diện. Ít như vậy thì bỏ ra là đủ.

## Đã kiểm tra

Cho bản 1 quyết định tháng 11 và tháng 12 giả lập bằng đúng code đang chạy, 8 lần với 8 bộ xúc xắc khác nhau. Model mới học từ tháng 11, rồi chấm thiệt hại tháng 12 bằng đủ đáp án:

| Model | Thiệt hại tháng 12 |
|---|---|
| Học với đủ đáp án | 1.615 triệu |
| Học với đáp án còn sót và 1 trên 20 | 1.612 đến 1.661 triệu |
| Bản 1 | 1.798 triệu |

Đề thi thiếu đáp án nói model mới hơn bao nhiêu phần trăm thì trung bình lệch so với sự thật 0,8 điểm phần trăm, nhỏ hơn mức 3% của cổng.

Tắt xúc xắc, không hỏi ai, hoặc hỏi nhiều gấp bốn lần: `check` đều dừng.

Đêm 01/01/2027 chạy bằng code mới cho ra đúng bảng học và bảng thi cũ, vì lúc đó chưa có ngày nào bị chặn.

## Xem ở đâu

Trên <http://decision.localhost>, lần được tung trúng ghi là **Hỏi (đáng lẽ chặn)**. Mỗi ngày chỉ có khoảng hai lần như vậy, nên dễ thấy hơn trong DBX, `S3: Iceberg`:

```sql
select d.decided_at, d.card_id, d.amount, d.payments_now, d.points, d.answer, c.confirmed
from fraud.decisions d left join fraud.confirmations c using (payment_id)
where d.points > d.block_above
order by d.decided_at desc
```

## Chỉnh ở đâu

`askOneIn` trong `platform/decision/values.yaml` của repo gitops. 20 là hỏi 1 trên 20, 0 là tắt. Mỗi quyết định ghi lại con số đang dùng lúc đó vào cột `ask_one_in` của `fraud.decisions`, nên đổi số này không làm sai dữ liệu cũ.
