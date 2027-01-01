# Chuông báo sớm: kẻ gian đổi cách làm mà đáp án chưa về

Mỗi đêm lúc 01:00, DAG `watch` nhìn lại ngày vừa qua và trả lời một câu: kẻ gian có đang đông lên không? Xem ở http://airflow.localhost, biểu đồ ở http://mlflow.localhost, thí nghiệm `watch`, file `watch.html` của đêm mới nhất.

## Chuyện tháng 12

Từ khoảng 08/12/2026, máy đọc trộm ở vài cửa hàng chép được nhiều thẻ. Kẻ gian dùng mỗi thẻ 1 đến 3 lần rồi bỏ, nên model bản 1 để lọt phần lớn. Số khoản trộm lọt qua tăng từ 27 lên khoảng 90 mỗi ngày.

`nightly` không thấy kịp. Khiếu nại cần tới 29 ngày để về đủ, nên bảng thi chỉ chạm tới ngày 08/12 vào đêm 07/01.

## Cách của project chứng khoán không thấy gì

Ở project trước ta canh **dữ liệu đầu vào**: số liệu hôm nay có lệch xa lúc train không. Thử lại cách đó ở đây, với bốn cột trong bảy tháng giả lập:

| Cột | Lệch nhiều nhất (PSI) | Mức thường bị coi là lệch |
|---|---|---|
| Số tiền | 0,0004 | 0,1 |
| Số lần quẹt trong 1 giờ | 0,0004 | 0,1 |
| Tổng tiền trong 1 giờ | 0,0005 | 0,1 |
| Điểm của model | 0,0006 | 0,1 |

Lý do: mỗi ngày có hơn 10.000 lần quẹt. Thêm 60 lần quẹt trộm vào đó thì không con số chung nào nhúc nhích. Cách này hợp khi **mọi người** cùng đổi, không hợp khi một nhóm rất nhỏ đổi.

## Hai đáp án về sớm

Đáp án đầy đủ thì phải chờ, nhưng có hai phần của nó về trước:

1. **Chủ thẻ nói "không phải tôi".** Khi bị hỏi, chủ thẻ trả lời trong vòng một phút.
2. **Khiếu nại về trong 10 ngày.** Chỉ là một phần nhỏ của mọi khiếu nại. Không đủ để biết có bao nhiêu vụ trộm, nhưng đủ để biết hôm nay có nhiều hơn mọi khi không.

Mỗi dấu hiệu là một chuông. Chuông so 7 ngày vừa qua với tối đa 28 ngày trước đó. Mức reo là mức thường lệ cộng ba lần độ dao động thường lệ. Cần ít nhất 14 ngày để biết thế nào là thường lệ, cộng 7 ngày để so.

![Hai chuông khi chạy trên tháng 12 giả lập](early.png)

Đợt tháng 12 và đợt cuối tháng 1, nếu chuông đã chạy từ trước:

| | Đợt tháng 12 | Đợt cuối tháng 1 |
|---|---|---|
| "Không phải tôi" | 18/12 | 29/01 |
| Khiếu nại sớm | 17/12 | 04/02 |
| Bảng thi của `nightly` chạm tới ngày đầu của đợt | 07/01 | |

Muốn xem tận nơi: MLflow, thí nghiệm `watch`, dòng **thử: ngày 2026-12-24 giả lập**, tab Artifacts, `watch.html`.

Một điểm yếu: sau một đợt lớn, "thường lệ" bị kéo cao lên khoảng một tháng, nên đợt kế tiếp phải lớn hơn mới reo.

## Vì sao cần cả hai chuông

"Không phải tôi" chỉ nghe được từ những người **bị hỏi**. Kẻ gian học được cách qua bước xác minh, ví dụ chiếm được số điện thoại, thì nó trả lời thay chủ thẻ: "đúng là tôi". Chuông đó im lặng.

Cho đợt trộm tháng 12 qua được xác minh ở nhiều mức khác nhau:

| Kẻ gian qua được xác minh | "Không phải tôi" | Khiếu nại sớm |
|---|---|---|
| 10% | reo 17/12 | reo 17/12 |
| 50% | reo 20/12 | reo 16/12 |
| 90% | **không reo** | reo 16/12 |

Tiền mất thì thế nào cũng có người gọi điện.

## Chuông reo thì sao

Ô đỏ trong DAG `watch` không phải lỗi chương trình, mà là câu "kẻ gian đang đông lên". Nó không tự đổi model và không dừng `nightly`.

Việc tiếp theo là của người: mở những vụ vừa bị báo ra xem, và hỏi model đang thiếu thông tin gì. Từ 18/12 tới 08/01, số tiền mất nhiều hơn mọi khi là 553 triệu, nên làm sớm là đáng. Với đợt tháng 12, câu trả lời là thêm hai feature về thói quen của thẻ: [habits.md](habits.md).

## Khi nào chuông bắt đầu chạy thật

API mới quyết định từ 01/01/2027. Chuông "không phải tôi" cần 21 ngày có số, nên sớm nhất là 22/01. Chuông khiếu nại bỏ thêm 10 ngày đầu, nên sớm nhất là đầu tháng 2. Trước đó hai ô có màu hồng (skipped): chưa đủ ngày để so.

Ngày nào máy chạy quá ít (dưới 1.000 lần quẹt được quyết định) thì bỏ qua, và lùi mốc trên thêm một ngày.

## Đã kiểm tra

- Cho bản 1 quyết định bảy tháng giả lập, máy luôn bật: cả hai chuông thấy cả hai đợt, không reo nhầm lần nào.
- Code đang chạy ra đúng những số mà một bản tính riêng ra, ở mọi ngày.
- Cho máy tắt ban đêm và nghỉ hẳn 8% số ngày, sáu lần ngẫu nhiên: trong nửa năm, chuông reo nhầm nhiều nhất một lần.
