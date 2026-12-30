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

## Chạy lại

Trong WSL, ở thư mục `~/work/fraud-detection/training`:

```sh
source ../../fraud-detection-terraform/floci/env.sh
MLFLOW_TRACKING_URI=http://mlflow.localhost uv run python rules.py
```

Kết quả nằm ở http://mlflow.localhost, thí nghiệm `fraud`. Mỗi lần chạy ghi cả mã phiên bản (snapshot) của ba bảng dữ liệu, nên sau này đọc lại được đúng dữ liệu hôm đó.
