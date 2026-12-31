# Đề thi cho model, và mốc phải vượt qua

## Ba khoảng thời gian

| Khoảng | Ngày | Dùng làm gì |
|---|---|---|
| Học | 01/09 đến 02/10 | Model xem giao dịch và đáp án |
| Chờ đáp án | 03/10 đến 31/10 | Không dùng |
| Thi | 01/11 đến 30/11 | Model đoán, rồi mới so với đáp án |

Giả vờ hôm nay là sáng 01/11 và model bắt đầu làm việc. Lúc đó khiếu nại của tháng 10 chưa về đủ: khách cần từ 3 đến 29 ngày mới báo. Một vụ trộm chưa ai báo trông y như giao dịch thật. Cho model học đoạn này là dạy nó rằng kẻ gian là khách tốt. Vì vậy phải bỏ 29 ngày trước ngày bắt đầu làm việc.

Tháng 11 cũng chỉ chấm được từ ngày 30/12, khi khiếu nại cuối cùng của nó đã về.

Đáp án lấy từ khiếu nại của khách (`fraud.complaints`), không lấy từ `simulator.truth`, vì ngân hàng thật không có bảng đó.

## Mốc phải vượt qua: luật tay

Tháng 11 có 304.989 giao dịch, trong đó 2.286 là gian lận, tổng 6,5 tỉ.

| Luật | Bắt được (recall) | Chặn trúng (precision) | Khách thật bị chặn | Tiền gian lận bị chặn |
|---|---|---|---|---|
| Cho qua hết | 0% | không có | 0 | 0 |
| Chặn trên 10 triệu | 7,3% | 39,5% | 257 | 2,8 tỉ |
| Chặn trên 5 triệu | 17,8% | 18,0% | 1.864 | 4,5 tỉ |
| Chặn trên 2 triệu | 32,7% | 5,4% | 13.123 | 5,6 tỉ |

Hạ mức tiền xuống thì bắt được nhiều hơn, nhưng chặn nhầm tăng nhanh hơn nhiều. Luật tay chỉ có một nút vặn, nên được cái này thì mất cái kia. Model phải bắt được nhiều hơn với **cùng số khách bị làm phiền**.

## Model đầu tiên

LightGBM, 100 cây, chỉ dùng ba feature: số lần quẹt trong 1 giờ, tổng tiền trong 1 giờ, và số tiền của giao dịch này. Mức điểm để chặn được chọn sao cho số khách thật bị chặn không vượt quá luật 5 triệu.

| | Khách thật bị chặn | Bắt được | Recall | Precision | Tiền gian lận bị chặn |
|---|---|---|---|---|---|
| Chặn trên 5 triệu | 1.864 | 408 | 17,8% | 18,0% | 4,5 tỉ |
| Model, chặn khi điểm trên 0,1035 | 1.666 | 1.074 | 47,0% | 39,2% | 4,8 tỉ |

- Model bắt gấp 2,6 lần số giao dịch, nhưng số tiền chỉ hơn 6%. Phần bắt thêm chủ yếu là các khoản nhỏ quẹt dồn dập.
- Có 84 giao dịch luật tay bắt được mà model bỏ qua: khoản 5 đến 7 triệu, gần như luôn là lần quẹt đầu tiên trong giờ.
- Model bỏ lọt 1.212 giao dịch, trong đó 987 là lần quẹt thứ nhất hoặc thứ hai trong giờ. Lúc đó ba feature này chưa có gì bất thường.
- Mức 0,1035 chọn bằng chính đáp án của đề thi, chỉ để so công bằng với luật tay. Ngưỡng dùng thật sẽ chọn theo tiền, ở phần sau.

## Xác minh, và hai ngưỡng tính theo tiền

Ngân hàng có ba câu trả lời: cho qua, xác minh (khách bấm xác nhận trong app), chặn. Model chỉ cho điểm. Hai ngưỡng chia điểm thành ba vùng, và được chọn sao cho tổng tiền mất là ít nhất.

Bốn giả định, không đo từ dữ liệu:

| Giả định | Mặc định |
|---|---|
| Chặn nhầm một khách | 200.000 đồng |
| Hỏi một khách thật | 5.000 đồng |
| Khách thật bỏ ngang khi bị hỏi (tính như bị chặn nhầm) | 5% |
| Kẻ gian vượt được xác minh | 10% |

Với bốn số đó, tổng thiệt hại của tháng 11:

| Cách làm | Tổng thiệt hại | Khách thật bị chặn | Khách thật bị hỏi |
|---|---|---|---|
| Cho qua hết | 6.510 triệu | 0 | 0 |
| Luật: chặn trên 5 triệu | 2.388 triệu | 1.864 | 0 |
| Model chỉ biết chặn, trên 0,0912 | 1.860 triệu | 2.415 | 0 |
| Model có xác minh: hỏi trên 0,0198, chặn trên 0,2676 | 1.051 triệu | 623 | 14.786 |

**Đã chọn ngày 31/12/2026: mức rẻ nhất**, tức hỏi trên 0,0198 và chặn trên 0,2676. Hai con số này chỉ đúng với model này. Model khác cho điểm khác, nên phải tính lại theo cùng nguyên tắc.

**Model đang dùng là bản sau đó**, `numbers as served` trong MLflow, đăng ký là model `fraud` bản 1. Nó học bằng đúng loại số mà nó sẽ nhận lúc quẹt thẻ, xem [skew.md](skew.md). Ngưỡng rẻ nhất của nó: hỏi trên 0,0198, chặn trên 0,2771, thiệt hại 1.071 triệu. Hai ngưỡng gắn vào bản model dưới dạng tag, vì chúng thuộc về đúng bản đó.

Trang kéo thử hai ngưỡng nằm cạnh model trong MLflow: mở lần chạy, tab **Artifacts**, file `thresholds.html`. Đổi giả định thì mức rẻ nhất cũng đổi. Chặn nhầm một khách mà mất 500.000 đồng thì ngưỡng chặn lên 0,6176.

Hai ngưỡng được chọn trên chính đề thi. Để thử xem có phải ăn may không, tôi chọn lại chúng bằng một model học đến 22/09 và mười ngày sau đó, rồi đem áp vào tháng 11: thiệt hại 1.088 triệu, chỉ hơn mức rẻ nhất 3,5%.

Phép tính này coi mỗi giao dịch là riêng lẻ. Thực tế, kẻ gian bị chặn một lần có thể bỏ đi hoặc thử tiếp.

## Nếu không chừa 29 ngày thì sao

Cùng các giao dịch từ 01/09 đến 31/10, học hai lần:

| Đáp án dùng để học | Gian lận model thấy | Tổng điểm cho tháng 11 | Bắt được khi giữ mức chặn 0,1035 |
|---|---|---|---|
| Đủ, như thể khiếu nại về ngay | 5.197 | 2.546 | 1.131 |
| Chỉ những gì đã về sáng 01/11 | 4.110 | 2.019 | 1.045 |

Thiếu đáp án làm mọi điểm thấp đi khoảng 20%, nên cùng một mức chặn thì bắt được ít hơn. Nhưng thứ tự nghi ngờ gần như không đổi: khi hạ mức chặn xuống cho số khách bị chặn bằng nhau, hai model bắt gần bằng nhau. Lý do là trong bộ giả lập, vụ nào bị báo muộn là ngẫu nhiên. Ngoài đời, nếu một kiểu trộm luôn bị báo muộn, model sẽ không học được đúng kiểu đó.

Ta chọn ngưỡng theo tiền, tức là coi điểm như xác suất, nên vẫn chừa 29 ngày.

## Chạy lại

Trong WSL, ở thư mục `~/work/fraud-detection/training`. Lệnh này train bản mới nhất; hai bảng về model đầu tiên ở trên là kết quả cũ, còn lưu trong MLflow.

```sh
source ../../fraud-detection-terraform/floci/env.sh
export MLFLOW_TRACKING_URI=http://mlflow.localhost
uv run python rules.py   # các luật tay
uv run python model.py   # train và chấm model
```

Kết quả nằm ở http://mlflow.localhost, thí nghiệm `fraud`. Mỗi lần chạy ghi cả mã phiên bản (snapshot) của ba bảng dữ liệu, nên sau này đọc lại được đúng dữ liệu hôm đó.
