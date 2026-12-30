# Dữ liệu lệch: vì sao "đúng 99%" vô nghĩa

Số liệu từ thế giới giả lập, từ 1/9 đến hết 30/12/2026: 1.231.631 giao dịch, trong đó 11.219 là gian lận. Tức cứ **1000 giao dịch có khoảng 9 gian lận**.

## Hai "model" không cần học gì

| | Không làm gì, cho qua hết | Luật tay: trên 5 triệu thì chặn |
|---|---|---|
| Tỉ lệ trả lời đúng | **99,09%** | **98,62%** |
| Bắt được gian lận | 0 trên 11.219 | 1.742 trên 11.219 |
| Tiền giữ lại được | 0 | 19 tỉ trên 29 tỉ |
| Khách thật bị chặn nhầm | 0 | 7.477 lần |

Luật tay rõ ràng có ích, vì nó giữ lại gần hai phần ba số tiền. Nhưng nếu chỉ nhìn tỉ lệ đúng thì nó **thua** việc không làm gì.

Lý do: gian lận quá ít, nên bỏ sót hết cũng chỉ sai 0,91%. Còn luật tay thì trả giá cho 7.477 lần chặn nhầm. Tỉ lệ đúng coi hai loại sai này như nhau, và cả hai đều chìm trong hơn một triệu giao dịch bình thường.

**Kết luận:** khi một loại rất hiếm, đừng hỏi "đúng bao nhiêu phần trăm". Hãy hỏi hai câu riêng: bắt được bao nhiêu kẻ gian, và làm phiền bao nhiêu khách thật.

## Kẻ gian mà luật tay không thấy

Thẻ `c01335` ở Đà Nẵng, bị trộm rạng sáng 21/12:

| Giờ | Cửa hàng | Số tiền |
|---|---|---|
| 02:29 | điện tử | 1.613.000 |
| 02:32 | đồ ăn | 210.000 |
| 02:38 | tạp hóa | 249.000 |
| 02:45 | quần áo | 911.000 |
| … | thêm 5 lần nữa | |

Chín lần trong 39 phút, không lần nào quá 5 triệu. Nhìn từng dòng thì không có gì lạ. Phải biết "thẻ này đã mua mấy lần trong 1 giờ qua" mới thấy, và đó là việc của Flink ở Phase 3.

## Tự xem dữ liệu

Mở http://dbx.localhost, bấm **New Query**, chọn kết nối **S3: Iceberg** rồi dán câu dưới đây. Muốn xem bảng mà không gõ gì thì mở **S3: Iceberg → fraud → Views → payments**.

```sql
FROM fraud.payments WHERE card_id = 'c01335' ORDER BY paid_at DESC;
```

Bảng `simulator.truth` là đáp án thật của từng vụ. Ngân hàng không bao giờ có bảng này, nên không feature nào được đọc nó.
