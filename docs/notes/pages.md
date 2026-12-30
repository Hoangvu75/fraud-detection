# Các trang web của project

| Công nghệ | Trang | Xem gì | Đăng nhập |
|---|---|---|---|
| Floci (S3, EKS, RDS, DynamoDB, SageMaker, Athena, Secrets Manager) | http://localhost:4566/_floci/ui | Danh sách tài nguyên AWS đang có | Không |
| Iceberg, RDS, DynamoDB, Kafka | http://dbx.localhost | Dữ liệu bên trong từng nơi | Mật khẩu, lệnh 1 |
| Argo CD | http://argocd.localhost | Những gì đang chạy trên EKS | `admin`, lệnh 2 |
| MLflow | http://mlflow.localhost | Các lần train và model đã đăng ký | Không |
| Feast | http://feast.localhost | Danh sách feature, và mỗi feature lấy từ đâu | Không |
| Airflow | http://localhost:8700 | Các DAG và lần chạy | Lệnh 3, tự đăng nhập và mở trang |
| Flink | http://localhost:8081 | Các job đang chạy | Không, nhưng phải chạy lệnh 4 trước |

Chạy trong WSL:

```sh
# 1. mật khẩu của DBX
kubectl --kubeconfig ~/.kube/fraud -n dbx get secret login -o jsonpath='{.data.password}' | base64 -d; echo
# 2. mật khẩu của Argo CD
kubectl --kubeconfig ~/.kube/fraud -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
# 3. Airflow
~/work/fraud-detection-terraform/floci/airflow.sh
# 4. Flink, chạy lại mỗi khi khởi động lại máy
~/work/fraud-detection-terraform/floci/flink.sh
```

## Trong DBX có gì

| Kết nối | Mở tới đâu | Là gì |
|---|---|---|
| S3: Iceberg | `fraud` → Views → `payments`, `cards`, `shops`, `complaints` | Lịch sử đầy đủ, dùng để train |
| S3: Iceberg | `simulator` → Views → `truth` | Đáp án thật của simulator. Không feature nào được đọc bảng này |
| DynamoDB | `fraud.card_1h` | Feature mới nhất của từng thẻ, dùng lúc quyết định. Feast mã hoá cả tên thẻ lẫn giá trị, nên nhìn thẳng vào đây không đọc được |
| MSK: Kafka | Topics → `payments` (giao dịch vào), `card_1h` (kết quả Flink đếm) → Messages | Dòng sự kiện |
| RDS: mlflow | `public` → Tables | Nơi MLflow cất điểm số. Xem trên trang MLflow dễ hơn |

Các kết nối chỉ cho đọc, để không lỡ tay sửa dữ liệu của MLflow hay Feast.
