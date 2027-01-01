# Mỗi đêm một model mới

Mỗi đêm lúc 02:00, Airflow chạy DAG `nightly`: học một model mới, cho nó thi, và nếu nó hơn hẳn model đang dùng thì mở pull request để bạn duyệt. Xem ở http://airflow.localhost, điểm ở http://mlflow.localhost, thí nghiệm `fraud`.

Tối 01/01/2027, lần đầu có model hơn hẳn: bản 2, học với năm feature. Airflow đã mở pull request, xem [bên dưới](#lần-đầu-qua-cổng). Model đang quyết định vẫn là bản 1 cho tới khi bạn merge.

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

## Bảy bước

| Bước | Làm gì | Chạy ở đâu |
|---|---|---|
| `gather` | Gom giao dịch, khiếu nại và câu trả lời của chủ thẻ đã về tới đêm đó, thành bảng học và bảng thi | Pod trên EKS |
| `check` | Dừng nếu dữ liệu lạ | Pod trên EKS |
| `train` | Học model từ bảng học | SageMaker |
| `exam` | Cho model mới và model đang dùng đoán cùng một bảng thi, ghi điểm vào MLflow | Pod trên EKS |
| `gate` | Dừng nếu model mới không đỡ thiệt hại được ít nhất 3% | Airflow |
| `latest` | Dừng nếu đây là chạy bù một đêm cũ | Airflow |
| `propose` | Đăng ký model vào MLflow, mở pull request | Pod trên EKS |

Dừng ở `gate` hay `latest` là chuyện bình thường: các ô sau có màu hồng (skipped), không phải màu đỏ.

Hai bảng và file model của mỗi đêm nằm ở `s3://fraud-lake/nightly/<đêm>/`.

`check` dừng khi:

- có ngày không có giao dịch nào, hoặc ít hơn 80% ngày bình thường (bình thường chỉ lệch nhau 3%);
- có ngày tỉ lệ trộm ngoài khoảng 0,2% đến 4% (từ trước tới nay là 0,38% đến 1,92%). Một ngày không có khiếu nại nào thường là khiếu nại bị mất trên đường đi, không phải kẻ trộm nghỉ. Học ngày đó là dạy model rằng kẻ trộm là khách tốt;
- có ngày hơn 20% lần quẹt thiếu thói quen của thẻ, tức là DAG `habits` không chạy, xem [habits.md](habits.md);
- số liệu vô lý: trùng mã giao dịch, số tiền bằng 0, tổng trong một giờ nhỏ hơn lần quẹt này;
- số lần được hỏi thay vì bị chặn lệch hẳn mức 1 trên 20, hoặc quá nhiều lần bị chặn mà không có ai đại diện: xem [blind.md](blind.md).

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

Đừng so hai dòng với nhau: mỗi đêm là một đề thi khác, và đề của đêm 31/12 chỉ dễ hơn một chút. Muốn biết model mới có hơn model đang dùng không thì phải cho cả hai thi cùng một đề.

## Hơn bao nhiêu mới đáng đổi

`exam` cho hai model đoán cùng một bảng thi. Mỗi model dùng hai ngưỡng của chính nó, và ta so số tiền thiệt hại:

| Đêm | Model đang dùng (bản 1) | Model của đêm đó | Model mới đỡ được |
|---|---|---|---|
| 23/12 | 1.089 triệu | 1.075 triệu | 1,35% |
| 30/12 | 1.071 triệu | 1.071 triệu | 0%, vì chính là bản 1 |
| 01/01 | 1.060 triệu | 1.064 triệu | -0,38%, tức là tệ hơn |

Đêm 23/12 model mới đỡ được 15 triệu. Có nên đổi không?

Thử nghĩ tới hai nhân viên học cùng một khoá, người này học hơn người kia vài ngày. Cho thi cùng một đề thì điểm vẫn lệch nhau chút ít, vì người này tình cờ gặp đúng mấy câu mình vừa học. Đổi sang đề khác thì có khi người kia lại hơn. Lệch kiểu đó là **may rủi**, không phải giỏi hơn.

Chuyện đó xảy ra thật ở đây: model của đêm 23/12 học **ít hơn** bản 1 đúng một tuần dữ liệu, cùng cách học, vậy mà vẫn "hơn" 1,35%.

Nên trước khi chọn mức, ta đo hai thứ:

| Đo gì | Lệch bao nhiêu |
|---|---|
| May rủi: cùng hai model đó, đổi ngẫu nhiên những thẻ và những ngày có trong đề, 2.000 lần | 1% đến 2,5% |
| Giỏi hơn thật: cho model biết thêm thẻ này bình thường quẹt bao nhiêu tiền | 6% đến 8% |

Mức **3%** nằm giữa hai khoảng đó. Con số 1,35% của đêm 23/12 nằm trong khoảng may rủi, nên không đổi. Mức này do bạn chọn ngày 01/01/2027, ghi ở `MIN_BETTER` trong `training/exam.py`.

Đặt mức 0%, tức là hơn chút nào cũng đổi, thì trong mười đêm từ 23/12 đến 01/01 có tới bảy đêm đòi đổi model, mà khách hầu như không được lợi gì. Mỗi lần đổi vẫn là một lần có thể hỏng. Đặt mức cao, ví dụ 10%, thì bỏ lỡ cả những lần hơn thật.

Model mới có một lợi thế nhỏ: hai ngưỡng của nó được chọn trên chính đề này, còn ngưỡng của model đang dùng thì chọn từ trước. Cho model đang dùng chọn lại ngưỡng thì nó đỡ thêm được 0,1% đến 0,5%, nhỏ hơn nhiều so với 3%.

## Khi có model hơn hẳn

1. `propose` đăng ký model vào MLflow thành bản kế tiếp, rồi đẩy nhánh `model/next` lên repo gitops.
2. GitHub mở pull request. Trong đó có bảng so hai model trên cùng đề: thiệt hại, tiền mất trộm, số khách tốt bị chặn, số khách tốt bị hỏi.
3. Bạn đọc rồi merge. Từ đó mọi thứ tự chạy như ở [decision.md](decision.md).

Airflow chỉ đề xuất, không tự đổi được model. Bạn chưa duyệt mà đêm sau lại có model khác hơn hẳn thì vẫn chỉ có một pull request, được thay bằng model mới hơn.

`latest` có mặt vì chạy bù: bù đêm 23/12 vào tháng sau thì model đó đã cũ, không được đề xuất nữa.

Airflow đẩy được nhánh nhờ một khoá riêng, chỉ dùng cho repo gitops. Repo đó không cho ai đẩy thẳng vào `main`, kể cả khoá này và kể cả chủ repo. Muốn thu hồi khoá thì xoá nó ở Settings, Deploy keys của repo gitops. Muốn thay khoá thì chạy `bootstrap/gitops-key.sh`.

## Lần đầu qua cổng

Ba feature thì mười đêm liền không model nào hơn hẳn. Thêm [hai feature về thói quen của thẻ](habits.md) thì qua ngay lần chạy đầu, tối 01/01/2027. Hai model thi cùng đề, 30 ngày từ 03/11 đến 02/12:

| | Bản 1, ba feature | Bản 2, năm feature |
|---|---|---|
| Thiệt hại | 1.060 triệu | 951 triệu, đỡ 10,3% |
| Trong đó tiền mất trộm | 709 triệu | 616 triệu |
| Khách thật bị hỏi | 15.159 | 11.728 |
| Khách thật bị chặn | 618 | 798 |
| Ngưỡng hỏi, ngưỡng chặn | 0,0198 và 0,2771 | 0,0178 và 0,1764 |

Ba thẻ cho thấy model mới khác ở đâu:

| Lần quẹt | Bản 1 | Bản 2 |
|---|---|---|
| c02175, kẻ gian: 2.874.000 đ, gấp 15 lần ngày thường, chỗ lạ | 0,017: cho qua | 0,058: hỏi |
| c02954, khách thật: 9.834.000 đ, gấp 3 lần ngày thường, chỗ quen | 0,135: hỏi | 0,014: cho qua |
| c01901, kẻ gian: lần quẹt thứ hai, 599.000 đ, tình cờ đúng cửa hàng chủ thẻ vừa ghé hai ngày trước | 0,039: hỏi | 0,005: cho qua |

Thẻ cuối là chỗ bản 2 kém hơn: nó tin chỗ quen, nên lần quẹt thứ ba mới hỏi. Tính chung thì bản 2 vẫn hơn, kể cả trên bốn quãng nó chưa từng học:

| Quãng | Bản 2 đỡ được |
|---|---|
| Đợt trộm cuối tháng 12 | 13,0% |
| Tháng 1 yên | 9,9% |
| Đợt trộm tháng 2 | 11,5% |
| Tháng 3 yên | 5,7% |

Ba quãng cuối lấy từ kịch bản của bộ giả lập. Ngoài đời không ai xem trước được.

## Airflow và Argo Workflows, trên cùng một việc

| | Argo Workflows (project chứng khoán) | Airflow |
|---|---|---|
| Khai báo | YAML, áp dụng bằng Argo CD | Python, Airflow tự lấy từ Git |
| Mỗi bước | Một pod | Tùy bước: pod, SageMaker, hoặc một hàm Python |
| Ngày của lần chạy | Ta tự truyền vào bằng tham số `session` | Có sẵn cho mọi lần chạy |
| Chạy bù | Ta tự viết lệnh `backfill` đi tìm phiên còn thiếu | Có sẵn một nút bấm |

Argo hợp khi mọi bước đều là container trên Kubernetes. Airflow hợp khi công việc gắn với ngày tháng và phải gọi nhiều dịch vụ khác nhau.

## Từ đêm 31/01/2027, không phải dòng nào cũng có đáp án

Từ đêm đó bảng thi có những ngày model đã chặn thẻ. Lần bị chặn thì bị bỏ ra, lần được hỏi thay vì bị chặn thì tính 20 lần (cột `weight`). Mọi ngày trước 01/01/2027 có `weight` bằng 1, nên các đêm trước đó cho ra đúng kết quả cũ. Xem [blind.md](blind.md).

## Khi có bước báo đỏ

| Bước | Xem gì |
|---|---|
| `gather`, `check`, `exam` | Bấm vào ô đỏ trên Airflow, tab Logs. `check` in từng câu: ngày nào, sai gì |
| `propose` | Tab Logs. Model đã đăng ký mà chưa có pull request thì Clear bước này là đủ, nó không đăng ký lần hai |
| `train` | Log của SageMaker nằm ở CloudWatch, không hiện trên Airflow. Chạy lệnh dưới đây trong WSL |

```sh
. ~/work/fraud-detection-terraform/floci/env.sh
aws logs tail /aws/sagemaker/TrainingJobs --since 1h
```

Sửa xong thì bấm vào ô đỏ, chọn **Clear Task Instance**, Airflow chạy tiếp từ bước đó. Chạy lại một đêm bao nhiêu lần cũng ra đúng những file đó.

Nếu dữ liệu của một đêm đã qua bị sai và vừa được sửa, chạy lại cả đêm đó từ `gather`. `train` sẽ học lại thật (`durable=False`). Mặc định của Airflow là lấy lại kết quả của lần train cũ: mọi ô vẫn xanh, nhưng model là bản học từ dữ liệu sai.

## Đã kiểm tra

- Đêm 30/12 cho ra đúng từng cây quyết định của model bản 1, vốn được train bằng tay ngày 31/12. Ngưỡng và thiệt hại cũng trùng.
- Điểm và ngưỡng của mọi đêm đã chạy trùng với kết quả tính riêng từ file gốc của bộ giả lập.
- Train một đêm hai lần ra hai file giống nhau từng byte.
- Năm loại dữ liệu hỏng đều bị `check` chặn: mất một ngày, mất nửa ngày, hai ngày không có khiếu nại, mọi dòng bị lặp đôi, số tiền bằng 0.
- Bộ lập lịch của Airflow chết giữa lúc train (hết bộ nhớ, đã sửa). Khoảng 5 phút sau nó tự nhận ra task bị mất và chạy lại.
- Trong lúc train, API vẫn trả lời khách bình thường: 99% dưới 51 ms.
- Cho hai model thi cùng đề: đêm 30/12 lệch đúng 0%, vì model của đêm đó chính là bản 1.
- Chạy lại đêm 23/12 và 01/01 trên cụm: `gate` dừng cả hai, hai bước sau được bỏ qua.
- Đường đi tới pull request đã chạy thử hai lần với GitHub thật, bằng cách tạm mở cổng: lần đầu mở pull request, lần hai cập nhật đúng pull request đó. Nó đã được đóng, không merge.
- Khoá của Airflow bị GitHub từ chối khi đẩy vào `main`, khi đẩy đè và khi xoá `main`.
