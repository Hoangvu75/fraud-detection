# Các trang web của project

| Công nghệ | Trang | Xem gì | Đăng nhập |
|---|---|---|---|
| **Biểu đồ kiến trúc** (LikeC4) | http://architecture.localhost | Các phần nối với nhau thế nào, từng bước một. Sửa trong `docs/architecture`, push lên `main` là trang tự đổi | Không |
| Floci (S3, EKS, RDS, DynamoDB, SageMaker, Athena, Secrets Manager) | http://localhost:4566/_floci/ui | Danh sách tài nguyên AWS đang có | Không |
| Iceberg, RDS, DynamoDB, Kafka | http://dbx.localhost | Dữ liệu bên trong từng nơi | Mật khẩu, lệnh 1 |
| Argo CD | http://argocd.localhost | Những gì đang chạy trên EKS | `admin`, lệnh 2 |
| **API quyết định** | http://decision.localhost | Khách đang quẹt và câu trả lời, kèm chỗ quẹt thử một thẻ. Giải thích ở [decision.md](decision.md) | Không |
| MLflow | http://mlflow.localhost | Các lần train và model đã đăng ký | Không |
| Feast | http://feast.localhost | Danh sách feature, và mỗi feature lấy từ đâu | Không |
| Airflow | http://airflow.localhost | DAG `nightly`: mỗi cột là một đêm, mỗi ô là một bước. Giải thích ở [nightly.md](nightly.md). DAG `habits` tính thói quen của từng thẻ, xem [habits.md](habits.md). DAG `watch` có hai chuông báo sớm, xem [early.md](early.md). DAG `compact` gom file nhỏ, xem [lake.md](lake.md) | `admin`, lệnh 3 |
| Flink | http://flink.localhost và http://flink-decisions.localhost | Job đếm, và job cất câu trả lời | Không |

Chạy trong WSL:

```sh
# 1. mật khẩu của DBX
kubectl --kubeconfig ~/.kube/fraud -n dbx get secret login -o jsonpath='{.data.password}' | base64 -d; echo
# 2. mật khẩu của Argo CD
kubectl --kubeconfig ~/.kube/fraud -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
# 3. mật khẩu của Airflow
kubectl --kubeconfig ~/.kube/fraud -n airflow get secret login -o jsonpath='{.data.password}' | base64 -d; echo
```

## Trong DBX có gì

| Kết nối | Mở tới đâu | Là gì |
|---|---|---|
| S3: Iceberg | `fraud` → Views → `payments`, `cards`, `shops`, `complaints` | Lịch sử đầy đủ, dùng để train. Flink ghi thêm mỗi 5 phút |
| S3: Iceberg | `fraud` → Views → `card_1h` | Kết quả Flink đếm cho từng giao dịch, từ 01/09. Feast đọc lịch sử ở đây |
| S3: Iceberg | `fraud` → Views → `card_30d` | Thói quen 30 ngày của từng thẻ, mỗi đêm một dòng cho mỗi thẻ. Airflow tính lúc 00:15 |
| S3: Iceberg | `fraud` → Views → `decisions`, `confirmations` | Câu trả lời của API kèm số model đã nhìn thấy, và chủ thẻ có xác nhận không. Từ 01/01/2027 |
| S3: Iceberg | `simulator` → Views → `truth` | Đáp án thật của simulator. Không feature nào được đọc bảng này |
| DynamoDB | `fraud.card_1h`, `fraud.card_30d` | Feature mới nhất của từng thẻ, dùng lúc quyết định. Feast mã hoá cả tên thẻ lẫn giá trị, nên nhìn thẳng vào đây không đọc được |
| MSK: Kafka | Topics → `payments` (từng lần quẹt), `decisions` (câu trả lời), `confirmations` (chủ thẻ xác nhận), `complaints` (khiếu nại), `card_1h` (kết quả Flink đếm) → Messages | Dòng sự kiện, có tin mới sau vài giây |
| RDS: mlflow | `public` → Tables | Nơi MLflow cất điểm số. Xem trên trang MLflow dễ hơn |

Tìm theo từ khóa trong Kafka không đủ: DBX chỉ quét tối đa 5.000 tin nhắn, nên với thẻ `c01901` nó ra 6 dòng thay vì 12. Muốn tìm đủ thì bấm đúp vào `S3: Iceberg` rồi chạy:

```sql
select paid_at, amount, payments_1h, amount_1h
from fraud.payments join fraud.card_1h using (payment_id, card_id, paid_at)
where card_id = 'c01901'
order by paid_at
```

Xem các giao dịch mới nhất đã cất vào S3 (Flink cất mỗi 5 phút):

```sql
select paid_at, card_id, amount, payments_1h, amount_1h
from fraud.payments join fraud.card_1h using (payment_id, card_id, paid_at)
order by paid_at desc
limit 20
```

Các kết nối chỉ cho đọc, để không lỡ tay sửa dữ liệu của MLflow hay Feast.

## Hỏi Feast

Trang của Feast chỉ là danh mục, không hỏi dữ liệu được. Trong WSL, ở thư mục `~/work/fraud-detection`:

```sh
./features/ask.sh c01901                                          # số mới nhất, từ DynamoDB
./features/ask.sh c01901 '2026-12-30 12:20' '2026-12-30 15:00'    # số biết được lúc đó, từ S3
```
