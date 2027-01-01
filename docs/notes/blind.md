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

## Chưa chữa

Hiện chưa sao: model phải chờ 29 ngày mới đủ đáp án, nên tới khoảng cuối tháng 1 mới có ngày học đầu tiên bị dính. Phải chữa xong trước lúc đó. Các cách sẽ thử ở Phase 6:

- Cố ý cho qua ngẫu nhiên một phần nhỏ những lần đáng lẽ bị chặn, để còn có đáp án.
- Bảng `fraud.decisions` ghi lần nào đã bị chặn, nên ít nhất không được coi chúng là khách thật. Chỉ bỏ chúng ra khỏi dữ liệu học thì chưa đủ: model vẫn không chặn được khoản nào trong tháng 12.
