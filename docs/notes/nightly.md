# Mỗi đêm một model mới

Mỗi đêm lúc 02:00, Airflow chạy DAG `nightly`: học một model mới rồi cho nó thi. Xem ở http://airflow.localhost, điểm ở http://mlflow.localhost, thí nghiệm `fraud`.

DAG chưa đem model nào ra dùng. Model đang quyết định vẫn là bản 1.

## Mỗi lần chạy thuộc về một đêm

Project chứng khoán có câu hỏi này: *máy tắt cả tuần trước, hôm nay vừa có model mới, bù dự đoán cho tuần trước bằng model nào?* Đáp án: bằng model của đúng tối đó, vì model mới đã thấy giá của tuần trước.

Ở đây cũng một nguyên tắc, nhưng cho việc train: **chạy bù đêm 20/12 thì chỉ được dùng những gì ngân hàng đã biết vào đêm 20/12.**

Một vụ có trong dữ liệu: tối 01/12, thẻ c04372 bị quẹt trộm 11 lần trong nửa tiếng, mất 44,7 triệu. Tới 26/12 chủ thẻ mới gọi báo.

- **Đêm 20/12:** chưa ai biết. Trong dữ liệu, 11 lần đó trông như khách thật. Vì vậy đề thi của đêm 20/12 dừng ở ngày 20/11, chưa đụng tới ngày 01/12.
- **Đêm 01/01:** mọi khiếu nại của ngày 01/12 đã về. 11 lần đó nằm trong đề thi, và được tính là trộm.

Cách làm: không bước nào được hỏi "hôm nay là ngày mấy". Airflow đưa cho mỗi lần chạy một ngày, và mọi bước chỉ tính từ ngày đó.

## Các mốc ngày của một đêm

Đếm lùi từ đêm đang chạy. Với đêm 01/01/2027:

| Khoảng | Ngày | Vì sao |
|---|---|---|
| Chờ đáp án | 03/12 đến 31/12 | Khách cần tới 29 ngày để báo mất tiền |
| Thi | 03/11 đến 02/12 | 30 ngày gần nhất đã đủ đáp án |
| Chờ đáp án | 05/10 đến 02/11 | Giả vờ model bắt đầu làm việc ngày 03/11, lúc đó tháng 10 chưa đủ đáp án |
| Học | 01/09 đến 04/10 | Từ ngày đầu tiên có dữ liệu |

Đêm sau thì mọi mốc dời thêm một ngày. Vì sao phải chờ 29 ngày: [exam.md](exam.md).

## Bốn bước

| Bước | Làm gì | Chạy ở đâu |
|---|---|---|
| `gather` | Gom giao dịch và những khiếu nại đã về tới đêm đó, thành bảng học và bảng thi | Pod trên EKS |
| `check` | Dừng nếu dữ liệu lạ | Pod trên EKS |
| `train` | Học model từ bảng học | SageMaker |
| `exam` | Cho model đoán bảng thi, chọn hai ngưỡng rẻ nhất, ghi điểm vào MLflow | Pod trên EKS |

Hai bảng và file model của mỗi đêm nằm ở `s3://fraud-lake/nightly/<đêm>/`.

`check` dừng khi:

- có ngày không có giao dịch nào, hoặc ít hơn 80% ngày bình thường (bình thường chỉ lệch nhau 3%);
- có ngày tỉ lệ trộm ngoài khoảng 0,2% đến 4% (từ trước tới nay là 0,38% đến 1,92%). Một ngày không có khiếu nại nào thường là khiếu nại bị mất trên đường đi, không phải kẻ trộm nghỉ. Học ngày đó là dạy model rằng kẻ trộm là khách tốt;
- số liệu vô lý: trùng mã giao dịch, số tiền bằng 0, tổng trong một giờ nhỏ hơn lần quẹt này.

## Chạy bù

Mở DAG `nightly`, bấm **Trigger**, chọn **Backfill**, rồi điền khoảng ngày. Mỗi lần chạy mang giờ 02:00, nên muốn gồm cả đêm cuối thì điền giờ kết thúc sau 02:00, ví dụ 03:00. Airflow tạo mỗi đêm một lần chạy và chạy lần lượt. Đêm sớm nhất là 20/12/2026.

Máy tắt nhiều đêm thì khi bật lại, Airflow chỉ tự chạy đêm gần nhất (`catchup=False`). Model của mấy đêm trước đó đã cũ hơn, bù lại cũng không ai dùng.

Ngày 01/01/2027 đã chạy bù các đêm từ 23/12. Sáu đêm gần nhất:

| Đêm | Bảng thi | Thiệt hại nếu dùng model đó |
|---|---|---|
| 27/12 | 29/10 đến 27/11 | 1.062 triệu |
| 28/12 | 30/10 đến 28/11 | 1.068 triệu |
| 29/12 | 31/10 đến 29/11 | 1.081 triệu |
| 30/12 | 01/11 đến 30/11 | 1.071 triệu |
| 31/12 | 02/11 đến 01/12 | 1.047 triệu |
| 01/01 | 03/11 đến 02/12 | 1.064 triệu |

Đừng so hai dòng với nhau: mỗi đêm là một đề thi khác, và đề của đêm 31/12 chỉ dễ hơn một chút. Muốn biết model mới có hơn model đang dùng không thì phải cho cả hai thi cùng một đề. Đó là phần sau.

## Airflow và Argo Workflows, trên cùng một việc

| | Argo Workflows (project chứng khoán) | Airflow |
|---|---|---|
| Khai báo | YAML, áp dụng bằng Argo CD | Python, Airflow tự lấy từ Git |
| Mỗi bước | Một pod | Tùy bước: pod, SageMaker, hoặc một hàm Python |
| Ngày của lần chạy | Ta tự truyền vào bằng tham số `session` | Có sẵn cho mọi lần chạy |
| Chạy bù | Ta tự viết lệnh `backfill` đi tìm phiên còn thiếu | Có sẵn một nút bấm |

Argo hợp khi mọi bước đều là container trên Kubernetes. Airflow hợp khi công việc gắn với ngày tháng và phải gọi nhiều dịch vụ khác nhau.

## Sẽ tự dừng từ đêm 31/01/2027

Đêm đó bảng thi chạm tới ngày 01/01/2027, ngày model bắt đầu chặn thẻ. Khoản bị chặn không có khiếu nại nên đáp án không còn đúng, xem [blind.md](blind.md). `gather` sẽ báo đỏ với lý do đó, cho tới khi ta chữa xong ở Phase 6.

## Khi có bước báo đỏ

| Bước | Xem gì |
|---|---|
| `gather`, `check`, `exam` | Bấm vào ô đỏ trên Airflow, tab Logs. `check` in từng câu: ngày nào, sai gì |
| `train` | Log của SageMaker nằm ở CloudWatch, không hiện trên Airflow. Chạy lệnh dưới đây trong WSL |

```sh
. ~/work/fraud-detection-terraform/floci/env.sh
aws logs tail /aws/sagemaker/TrainingJobs --since 1h
```

Sửa xong thì bấm vào ô đỏ, chọn **Clear Task Instance**, Airflow chạy tiếp từ bước đó. Chạy lại một đêm bao nhiêu lần cũng ra đúng những file đó.

## Đã kiểm tra

- Đêm 30/12 cho ra đúng từng cây quyết định của model bản 1, vốn được train bằng tay ngày 31/12. Ngưỡng và thiệt hại cũng trùng.
- Điểm và ngưỡng của mọi đêm đã chạy trùng với kết quả tính riêng từ file gốc của bộ giả lập.
- Train một đêm hai lần ra hai file giống nhau từng byte.
- Năm loại dữ liệu hỏng đều bị `check` chặn: mất một ngày, mất nửa ngày, hai ngày không có khiếu nại, mọi dòng bị lặp đôi, số tiền bằng 0.
- Bộ lập lịch của Airflow chết giữa lúc train (hết bộ nhớ, đã sửa). Khoảng 5 phút sau nó tự nhận ra task bị mất và chạy lại.
- Trong lúc train, API vẫn trả lời khách bình thường: 99% dưới 51 ms.
