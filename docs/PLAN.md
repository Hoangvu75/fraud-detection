# Kế hoạch: phát hiện gian lận thẻ theo thời gian thực

Bắt đầu ngày 2026-12-30. Phase 0 xong ([kết quả](notes/trial.md)). Đang ở Phase 1, bộ giả lập đã chạy ([bài đầu tiên](notes/imbalance.md)).

## 1. Bài toán

Khách quẹt thẻ. Trong khoảng 0,1 giây, hệ thống phải trả lời một trong ba:

- **Cho qua.**
- **Xác minh:** giữ giao dịch lại, khách nhập OTP hoặc bấm xác nhận trong app thì được mua tiếp.
- **Chặn.**

Xác minh không hoàn hảo. Có khách thật thấy phiền nên bỏ món hàng, và có kẻ gian qua được vì đang cầm điện thoại hoặc lừa được mã OTP. Bộ giả lập phải có cả hai, nếu không số tiền giữ lại được sẽ đẹp hơn thực tế.

Ví dụ: thẻ A thường mua 2 đến 3 lần mỗi ngày, mỗi lần khoảng 200 nghìn. Tối nay thẻ này mua 9 lần trong 10 phút, ở 9 cửa hàng lạ. Từng giao dịch riêng lẻ trông bình thường. Chỉ khi biết "9 lần trong 10 phút" mới thấy lạ, và con số đó phải có ngay lúc giao dịch thứ 9 đến, không đợi tối mới tính.

### Khác gì project chứng khoán

| | Chứng khoán | Gian lận thẻ |
|---|---|---|
| Nhịp | Mỗi tối một lần | Từng giao dịch, liên tục |
| Đáp án đến khi nào | Đúng 5 phiên sau | Vài ngày đến vài tuần, và có giao dịch không bao giờ có đáp án |
| Model có học được không | Gần như không, thị trường quá nhiễu | Có, vì kẻ gian để lại dấu vết |
| Thế giới có đổi không | Đổi, nhưng train lại không giúp gì | Kẻ gian đổi cách làm, nên train lại có ích thật |
| Sai thì mất gì | Khó đo | Đo được bằng tiền |

Hai dòng "học được" và "train lại có ích" là lý do chính chọn bài này. Project trước dạy cả dây chuyền nhưng model không có gì để khoe. Ở đây bạn sẽ thấy model tốt lên, xấu đi, và được cứu lại.

### Dữ liệu

Tự viết bộ giả lập, vì dữ liệu thẻ thật không ai công bố. Ý tưởng dựa trên [Fraud Detection Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/SimulatedDataset.html), nhưng không dùng code của họ vì giấy phép GPL.

- **Được:** biết đáp án thật của mọi giao dịch, kể cả giao dịch đã chặn. Ngân hàng thật không có điều này, nên ta đo được những thứ họ chỉ đoán. Ta cũng tua nhanh được thời gian: một tuần trong vài phút.
- **Mất:** điểm của model không nói gì về đời thật. README phải ghi rõ điều đó.

## 2. Bạn sẽ học gì

| Kiến thức MLOps | Mới hay củng cố |
|---|---|
| Dữ liệu lệch: cứ 1000 giao dịch chỉ khoảng 9 gian lận, nên đoán "tất cả đều sạch" cũng đúng 99,1% | Mới |
| Chọn hai ngưỡng, xác minh và chặn, theo tiền chứ không theo điểm | Mới |
| Feature tính trên dòng dữ liệu, và cách giữ nó giống hệt lúc train | Mới, nối tiếp bài lệch train và serve |
| Đáp án đến trễ, và đáp án bị che vì ta đã chặn | Mới |
| Drift thật: khi nào train lại, và đo xem có ích không | Củng cố, lần này kết quả khác |
| Chạy thử model mới trong bóng tối (shadow) | Mới, họ hàng của canary |
| Giới hạn thời gian trả lời, và làm gì khi model chết | Mới |
| Registry, cổng chất lượng, pull request chọn model, theo dõi | Củng cố, làm nhanh |

## 3. Công cụ mới, nói ngắn gọn

- **Kafka:** cuốn sổ ghi sự kiện. Ai cũng ghi thêm vào cuối, nhiều nơi cùng đọc, đọc lại từ đầu được.
- **Flink:** chương trình chạy mãi, đọc sổ đó và luôn giữ sẵn các con số như "thẻ A mua mấy lần trong 1 giờ qua". Chết giữa chừng thì chạy tiếp từ chỗ dở, không đếm sót hay đếm đúp trong trạng thái của nó.
- **Airflow:** người lập lịch cho việc theo mẻ, như train mỗi đêm. Cùng vai với Argo Workflows, nhưng là cái tên phổ biến nhất trong nghề dữ liệu.
- **DynamoDB:** kho feature mới nhất để API hỏi. Vai của PostgreSQL ở project trước.
- **Iceberg:** bảng dữ liệu trên S3 có lịch sử. Xem lại được bảng của một thời điểm trước, trong 7 ngày. Dữ liệu đã dùng để train thì được chép ra một bản riêng, giữ mãi ([lake.md](notes/lake.md)). Vai của DVC ở project trước.
- **SageMaker:** AWS chạy hộ việc train và phục vụ model.

### Công cụ cũ đi đâu

Phần lớn vẫn dùng, để bạn ôn trên một bài toán khác.

| Project chứng khoán | Ở đây | Ôn ở phase |
|---|---|---|
| MLflow | **Giữ**: ghi các lần train, registry, model card | 2, 5, 6 |
| LightGBM, Optuna | **Giữ**. Lần này tinh chỉnh có thể thấy khác biệt thật | 2 |
| Pandera | **Giữ**: chặn dữ liệu hỏng trước khi train | 1, 5 |
| Feast | **Lên chính thức**. Trước chỉ làm thử một góc | 3, 5 |
| Evidently | **Giữ**: drift | 6, 7 |
| FastAPI, Prometheus, Grafana | **Giữ** | 4, 7 |
| DVC | Đổi sang Iceberg. Cùng việc: đóng băng đúng dữ liệu đã train | 5 |
| Argo Workflows | Đổi sang Airflow. Cùng việc: chạy các bước theo lịch, chạy bù | 5 |
| KServe | Đổi sang SageMaker endpoint. Cùng việc: phục vụ model qua HTTP | 4 |
| PostgreSQL làm online store | Đổi sang DynamoDB. Cùng việc: feature mới nhất cho API | 3 |
| Argo CD | **Giữ**, cho phần chạy trên EKS | |
| Vault | Đổi sang AWS Secrets Manager và External Secrets | |
| Cilium, Kyverno | Không dùng. Đó là nền tảng K8s, không phải MLOps | |

Vì sao Feast lần này đáng dùng: có hai đối tượng (thẻ và cửa hàng), nhiều độ dài cửa sổ, và đáp án đến trễ. Ghép đúng "lúc đó đã biết gì" cho từng giao dịch là việc Feast sinh ra để làm.

**Cách ôn:** mỗi phase mở đầu bằng một tình huống cũ lấy từ [review.md](https://github.com/Hoangvu75/stock-prediction/blob/main/docs/notes/review.md), rồi so công cụ cũ và mới trên cùng một việc.

## 4. Kiến trúc

```mermaid
flowchart LR
  sim[Bộ giả lập] -->|quẹt thẻ| api[API quyết định]
  api -->|đọc feature| feast[Feast]
  feast --- ddb[(DynamoDB)]
  api -->|xin điểm| ep[SageMaker endpoint]
  api -->|giao dịch và quyết định| kafka[[Kafka]]
  sim -->|khiếu nại, đến trễ| kafka
  kafka --> flink[Flink]
  flink -->|feature mới nhất| feast
  flink -->|toàn bộ lịch sử| lake[(Iceberg trên S3)]
  lake -->|dữ liệu train đúng thời điểm| feast
  feast --> airflow[Airflow]
  airflow -->|train| sm[SageMaker training]
  sm --> mlflow[MLflow registry]
  mlflow -->|pull request, người duyệt| ep
  kafka -->|chấm thử| shadow[Model mới, shadow]
  api --> mon[Prometheus, Grafana]
  flink --> mon
```

Ba quyết định quan trọng:

1. **API quyết định, Flink chuẩn bị.** Khách chờ API, không chờ Flink. Flink chậm vài giây thì API vẫn trả lời, chỉ là feature cũ hơn vài giây.
2. **Một định nghĩa feature, hai cách chạy.** Flink chạy cùng một câu SQL trên dòng sự kiện để phục vụ, và trên lịch sử để tạo dữ liệu train. Đây là cách chống lệch giữa train và serve.
3. **Dùng lại những gì đã đúng:** Git chọn model đang chạy, câu trả lời nào cũng được ghi lại và tính lại để đối chiếu.

### Ba repo

| Repo | Chứa gì | Áp dụng thế nào |
|---|---|---|
| [fraud-detection](https://github.com/Hoangvu75/fraud-detection) | Code: giả lập, feature, train, API, DAG | |
| [fraud-detection-terraform](https://github.com/Hoangvu75/fraud-detection-terraform) | Floci và mọi tài nguyên AWS: S3, Kafka, EKS, PostgreSQL, secret | `./floci/up.sh`. GitHub không với tới máy này nên merge không tự apply |
| [fraud-detection-gitops](https://github.com/Hoangvu75/fraud-detection-gitops) | Những gì chạy trên EKS: Airflow, Flink, MLflow, Feast UI, DBX, Argo CD, gateway, sau này là API và Grafana | Argo CD tự đồng bộ |

## 5. Floci hay LocalStack

Cột Floci đã chạy thử ở Phase 0. Cột LocalStack theo tài liệu, tra ngày 2026-12-30.

| | Floci (miễn phí, MIT) | LocalStack Student |
|---|---|---|
| Flink | Bản 1.15 đến 2.3, Flink thật | Cao nhất 1.20, song song cố định là 1 |
| Lưu trạng thái Flink (snapshot) | Tạo được, chưa khôi phục được qua API | Không có |
| Airflow | 3.3.1, nhưng chỉ ở bản build hằng đêm. Bản chính thức 2.7.0 dừng ở Airflow 2.11.2 | Đến 3.0.6 |
| SageMaker train và endpoint | Có, container thật | Có |
| SageMaker Pipelines, Model Registry | Không | Có |
| EKS | Có, k3s thật | Chưa kiểm tra |
| Trang quản lý | Có, http://localhost:4566/_floci/ui | Có |
| Cần token | Không | Có, và gắn với tài khoản sinh viên của bạn |

**Chọn Floci làm chính**, vì nó miễn phí và chạy phần mềm thật bên trong. **LocalStack dùng ở Phase 8**, cho phần Floci không có và để thử xem cùng bộ Terraform có chạy được ở nơi khác không.

**Airflow và Flink chạy trên EKS, không dùng MWAA và Managed Flink.** Đổi ngày 2026-12-30 theo ý bạn, sau khi đã thử cả hai cách. DAG và câu SQL viết như nhau, nhưng trên EKS được thêm ba thứ: địa chỉ cố định, Argo CD quản lý, và Flink khởi động lại từ checkpoint. Bản Managed Flink của Floci bỏ qua checkpoint nên đếm trùng.

**Phiên bản:** Flink 2.2 (bản mới nhất có đủ connector cho Kafka và Iceberg), Airflow 3.4.1, Python 3.12.

**Kafka hay Kinesis?** Kafka, qua dịch vụ MSK. Kinesis nhẹ hơn nhưng chỉ có ở AWS, còn Kafka gặp ở khắp nơi.

## 6. Các phase

Mỗi phase xong khi chạy được thật và có số đo, giống project trước.

### Phase 0. Chạy thử trước khi hứa

Dựng Floci rồi thử bốn việc nhỏ nhất: Flink đọc Kafka rồi đẩy feature qua Feast vào DynamoDB, ghi Iceberg, một DAG Airflow, một lần train và một endpoint SageMaker. Đo RAM từng thứ.

**Xong khi:** cả bốn chạy, có bảng RAM. Cái nào hỏng thì đổi phương án ngay ở đây.

### Phase 1. Thế giới giả lập

Khách, cửa hàng, giao dịch, và ba kiểu gian lận: thẻ bị trộm mua dồn dập, cửa hàng bị cài máy đọc trộm, và số tiền tăng vọt. Khiếu nại đến sau 3 đến 30 ngày.

**Bạn học:** dữ liệu lệch, vì sao "đúng 99%" vô nghĩa, và hai loại sai: bỏ lọt kẻ gian, chặn nhầm khách.

### Phase 2. Model đầu tiên, chưa có real-time

Bắt đầu bằng luật tay như "trên 5 triệu thì chặn", rồi LightGBM phải thắng được luật đó. Chia dữ liệu theo thời gian, chừa khoảng trống cho đáp án đến trễ. Bộ giả lập có thêm bước xác minh, rồi chọn hai ngưỡng theo tiền: từ điểm nào thì xác minh, từ điểm nào thì chặn.

**Bạn học:** precision và recall bằng ví dụ, đường cong đánh đổi, tính tiền cho từng ngưỡng, và vì sao "model bắt được" khác "hệ thống ngăn được". **Bạn quyết:** hai ngưỡng.

**Đã làm (30/12/2026):** luật tay và model LightGBM đầu tiên, chấm trên cùng một đề thi. Có trang chọn hai ngưỡng theo tiền trong MLflow. Kết quả ở [exam.md](notes/exam.md). Bạn đã chọn mức rẻ nhất: hỏi trên 0,0198, chặn trên 0,2676 (31/12/2026). Sau khi chữa lệch số ở Phase 3, ngưỡng chặn tính lại là 0,2771. Bộ giả lập sẽ trả lời xác minh từ Phase 4, khi có API để hỏi.

### Phase 3. Kafka, Flink và Feast

Các feature của Phase 2 giờ được tính liên tục, khai báo trong Feast và để sẵn trong DynamoDB.

**Đã làm trước, từ 30/12/2026:** cả luồng tự chạy trên EKS với một cặp feature (số lần và tổng tiền trong 1 giờ). Bộ giả lập gửi giao dịch đúng giờ, Flink đếm và cất vào S3, `push.py` ghi số mới nhất vào DynamoDB. Phần còn lại của phase này là thêm feature và hai cái bẫy dưới đây.

**Bạn học:** giờ xảy ra khác giờ đến, giao dịch đến muộn, cửa sổ thời gian. Có hai bẫy sẽ gặp thật:

- Thẻ A mua 9 lần rồi im 2 tiếng. Con số "9 lần trong 1 giờ" vẫn nằm trong kho, vì không có sự kiện mới nào để cập nhật nó.
- Lúc train, giao dịch hiện tại đã nằm trong phép đếm. Lúc phục vụ thì chưa.

Đã đo ngày 31/12/2026: để nguyên hai bẫy này thì thiệt hại tăng từ 1.051 lên 4.479 triệu. Đã chữa cùng ngày: một công thức dùng cho cả lúc học và lúc trả lời, model học lại còn 1.071 triệu, xem [skew.md](notes/skew.md).

**Xong khi:** feature lúc phục vụ và lúc train khớp nhau trên mọi giao dịch, hoặc giải thích được từng chỗ lệch.

### Phase 4. API quyết định

Đọc feature, xin điểm, áp ngưỡng, trả lời. Mục tiêu 99% câu trả lời dưới 100 ms, đo bằng thử tải.

**Bạn học:** model chết thì cho qua hết, chặn hết, hay lùi về luật tay? **Bạn quyết** câu này, vì nó là chuyện tiền chứ không phải kỹ thuật.

**Đã làm (01/01/2027):** API chạy trên EKS, model fraud bản 1 chạy ở SageMaker Endpoint, đổi model bằng một pull request. Bạn đã chọn: model chết thì dùng luật tay, không bao giờ chặn. Cách chạy và số đo ở [decision.md](notes/decision.md).

**Cũng trong ngày 01/01/2027:** khách giả lập quẹt qua API và trả lời khi bị hỏi. Mọi câu trả lời được ghi lại kèm số model đã nhìn thấy. Hệ quả: khoản trộm bị chặn không còn khiếu nại, xem [blind.md](notes/blind.md).

**Còn lại:** thử tải lâu hơn, và tính hệ thống ngăn được bao nhiêu tiền sau vài ngày chạy.

### Phase 5. Airflow

Mỗi đêm: gom đáp án mới về, tạo dữ liệu train, kiểm tra, train trên SageMaker, qua cổng chất lượng, mở pull request.

**Bạn học:** Airflow so với Argo Workflows trên cùng một việc, chạy bù ngày cũ, và vì sao không được train trên những ngày chưa đủ đáp án.

**Đã làm (01/01/2027):** mỗi đêm lúc 02:00, DAG `nightly` gom dữ liệu, kiểm tra, train trên SageMaker và cho model thi. Chạy bù được đêm cũ, và mỗi đêm chỉ dùng những gì đã biết tới đêm đó, xem [nightly.md](notes/nightly.md).

Model mới và model đang dùng thi cùng một đề. Đỡ thiệt hại ít nhất 3% thì Airflow mở pull request, bạn duyệt.

Mỗi đêm lúc 03:00, DAG `compact` gom các file nhỏ trong kho Iceberg, xem [lake.md](notes/lake.md).

**Phase 5 đã xong.**

### Phase 6. Kẻ gian đổi cách làm

Phần hay nhất. Bộ giả lập đổi chiến thuật giữa chừng, model tụt điểm thật, và ta phải nhận ra khi đáp án còn chưa về.

**Bạn học:**

- Giao dịch đã chặn thì không ai biết nó có gian lận thật không. Train lại chỉ trên phần được cho qua thì model dần mù đúng chỗ nó từng giỏi.
- Giao dịch qua được xác minh chưa chắc là của khách thật. Nếu sau đó có khiếu nại thì đáp án theo khiếu nại, không theo OTP.
- Cách chữa: cứ 20 giao dịch đáng lẽ bị chặn thì hỏi chủ thẻ 1 lần, chọn ngẫu nhiên, để lấy đáp án. Tốn bao nhiêu tiền, đáng không? Ta đo được cả hai.
- Nhận ra kẻ gian đổi cách làm khi khiếu nại chưa về đủ: canh dữ liệu đầu vào không thấy, canh câu trả lời của chủ thẻ và khiếu nại sớm thì thấy.
- Chuông reo rồi thì làm gì: hỏi nhiều hơn, tìm cửa hàng mà các thẻ bị trộm từng quẹt chung, hay cho model biết thêm. Đo trên đợt khác mới thấy cách nào thật sự có ích.
- Chạy model mới trong bóng tối, so với model cũ trên cùng giao dịch, rồi mới đổi.

**Đã xong (01/01/2027):** ba gạch đầu dòng đầu tiên, xem [blind.md](notes/blind.md). DAG `watch` có hai chuông báo sớm, xem [early.md](notes/early.md). Sau khi chuông reo, bạn chọn thêm hai feature về thói quen của thẻ, xem [habits.md](notes/habits.md). **Còn lại:** chạy model mới trong bóng tối.

### Phase 7. Theo dõi và sự cố

Trước hết là trace: mỗi lần quẹt thẻ thấy được DynamoDB, model và Kafka mất bao lâu, và vì sao lần đó phải dùng luật tay. OpenTelemetry tạo trace, Tempo lưu, xem trong Grafana. Mã trace được ghi vào topic `decisions`, để từ một giao dịch bị chặn mở được cả điểm của model lẫn trace.

Cảnh báo tính bằng phút: tỉ lệ chặn, phân bố điểm, Flink trễ bao lâu, feature cũ bao nhiêu giây. Sau đó là hai sự cố ẩn, bạn tìm nguyên nhân từ triệu chứng.

### Phase 8. LocalStack, và AWS thật nếu bạn muốn

Chạy cùng bộ Terraform trên LocalStack. Dựng lại phần train bằng SageMaker Pipelines và Model Registry để so với Airflow và MLflow. Lên AWS thật là tùy chọn: tôi tính giá trước và chỉ làm khi bạn đồng ý.

## 7. Rủi ro đã biết

| Rủi ro | Cách xử lý |
|---|---|
| **RAM.** Cluster chứng khoán đã xóa ngày 2026-12-30, nên WSL còn trống khoảng 16 GB. Cả bộ đang chạy dùng khoảng 7 GB, tính cả Airflow và Flink | Còn dư khoảng 9 GB. Mỗi ứng dụng Flink thêm khoảng 1 đến 1,7 GB, nên gom nhiều câu SQL vào một ứng dụng |
| Flink không ghi thẳng được vào bảng DynamoDB của Feast, vì Feast có định dạng riêng | Đẩy qua Feast (push). Đã chạy được ở Phase 0 |
| Flink khởi động lại thì đọc Kafka từ đầu, nên mỗi giao dịch bị ghi vào kho hai lần (gặp thật ở Phase 0) | Đã xử lý bằng Flink operator: giết cả hai pod thì job chạy tiếp từ checkpoint, số dòng không đổi. Thử lại với bảng Iceberg ngày 30/12: giết Flink, bộ giả lập và `push.py` cùng lúc, không giao dịch nào thiếu hay trùng |
| Topic `card_1h` có hai phần (partition) và Flink ghi không kèm khóa, nên kết quả của cùng một thẻ nằm ở cả hai phần và có thể được đọc sai thứ tự. Đo thật: 2 trên 3.746 thẻ trong Feast giữ số cũ | Đã sửa: Flink ghi kèm khóa là mã thẻ. So lại toàn bộ 3.581 thẻ, không thẻ nào sai |
| Vài thư viện (DuckDB, PyArrow, pyiceberg) không đọc địa chỉ của Floci mà hỏi thẳng AWS thật (bị từ chối vì key giả) | Khai báo địa chỉ và vùng ở từng nơi dùng. Feast đọc lịch sử từ bảng Iceberg, địa chỉ nằm trong biến `PYICEBERG_CATALOG__FRAUD__S3__ENDPOINT` |
| Mỗi 5 phút Flink ghi thêm file nhỏ vào S3, nên sau vài tuần đọc sẽ chậm dần. Đo thật: 0,06 giây thành 10,9 giây sau một tháng | Đã xử lý: DAG `compact` gom file nhỏ và bỏ phiên bản cũ mỗi đêm |
| Flink SQL không cho trộn cửa sổ 1 giờ và 7 ngày trong một câu khi chạy liên tục | Mỗi độ dài một câu. Nếu quá vướng thì viết phần đó bằng Java, vẫn một code cho hai cách chạy |
| Floci mới ra đời tháng 2/2026 và đổi nhanh | Ghim phiên bản. Kafka và Kubernetes bên trong là đồ thật, nên nếu cần có thể chạy chúng không qua Floci |
| Floci cần quyền điều khiển Docker trên máy | Chỉ mở cổng cho máy này, dùng image ghim theo digest |

## 8. Chưa đưa vào

- **Mạng nơ-ron, đồ thị:** LightGBM là đủ cho bài này. Mục tiêu là hệ thống quanh model.
- **LLM:** đã học ở project trước.
