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

## Nếu không chừa 29 ngày thì sao

Cùng các giao dịch từ 01/09 đến 31/10, học hai lần:

| Đáp án dùng để học | Gian lận model thấy | Tổng điểm cho tháng 11 | Bắt được khi giữ mức chặn 0,1035 |
|---|---|---|---|
| Đủ, như thể khiếu nại về ngay | 5.197 | 2.546 | 1.131 |
| Chỉ những gì đã về sáng 01/11 | 4.110 | 2.019 | 1.045 |

Thiếu đáp án làm mọi điểm thấp đi khoảng 20%, nên cùng một mức chặn thì bắt được ít hơn. Nhưng thứ tự nghi ngờ gần như không đổi: khi hạ mức chặn xuống cho số khách bị chặn bằng nhau, hai model bắt gần bằng nhau. Lý do là trong bộ giả lập, vụ nào bị báo muộn là ngẫu nhiên. Ngoài đời, nếu một kiểu trộm luôn bị báo muộn, model sẽ không học được đúng kiểu đó.

Ta chọn ngưỡng theo tiền, tức là coi điểm như xác suất, nên vẫn chừa 29 ngày.

## Chạy lại

Trong WSL, ở thư mục `~/work/fraud-detection/training`:

```sh
source ../../fraud-detection-terraform/floci/env.sh
export MLFLOW_TRACKING_URI=http://mlflow.localhost
uv run python rules.py   # các luật tay
uv run python model.py   # train và chấm model
```

Kết quả nằm ở http://mlflow.localhost, thí nghiệm `fraud`. Mỗi lần chạy ghi cả mã phiên bản (snapshot) của ba bảng dữ liệu, nên sau này đọc lại được đúng dữ liệu hôm đó.
