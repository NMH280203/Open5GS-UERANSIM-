# Open5GS-UERANSIM-

Mã nguồn Open5GS, UERANSIM và cấu hình Docker Compose cho mô hình 5G Core với hai network slice.

## Cấu trúc

```text
open5gs/                         Mã nguồn Open5GS 2.8.0
UERANSIM/                        Mã nguồn UERANSIM 3.3.0
docker/open5gs/                  Dockerfiles, Helm và các kịch bản Compose
configs/network-slicing/         Cấu hình 5G Core, gNB và hai UE
docker-compose.yml               Điểm chạy Compose cho hai slice
```

Kịch bản hai slice build image `open5gs-local:2.8.0` từ `open5gs/` và `ueransim-local:3.3.0` từ `UERANSIM/`. Các kịch bản khác trong `docker/open5gs/` vẫn dùng cấu hình build và image riêng của chúng. Máy chạy cần Docker với Linux containers, SCTP và thiết bị TUN; trên macOS, hai tiến trình chạy trong máy ảo Linux của Docker Desktop.

## Hai network slice

| UE | SST | SD | Mạng IP |
| --- | --- | --- | --- |
| UE1 | 1 | `000001` | `10.45.0.0/16` |
| UE2 | 1 | `000002` | `10.46.0.0/16` |

Cấu hình đang dùng nằm tại `configs/network-slicing/`. MongoDB được tạo bởi Compose; job `subscriber-init` tự thêm hai IMSI mẫu nếu chúng chưa tồn tại. Job báo lỗi và không sửa dữ liệu nếu một IMSI đã tồn tại với khóa hoặc slice khác. Xem thêm [tài liệu network slicing](docker/open5gs/docs/deployments/network-slicing.md).

Từ thư mục gốc repo:

```bash
docker compose config --quiet
docker compose build nrf gnb
docker compose up -d
bash docker/check-slices.sh
IPERF_DURATION=15 bash docker/measure-slices.sh
docker compose logs ue1 ue2
docker compose down
```

`check-slices.sh` đợi mỗi UE nhận IP qua `uesimtun0` rồi ping container đo kiểm qua tunnel. `measure-slices.sh` chạy 20 gói ping lúc không tải, iPerf3 uplink/downlink và ping trong khi downlink có tải cho từng slice; lưu trạng thái PDU session, ping, JSON và CSV vào thư mục `results/run-<timestamp>/`. Tăng thời gian bằng `IPERF_DURATION=60`; chạy script nhiều lần để so sánh độ biến thiên. Máy host cần `jq` để tạo CSV.

Khi đã lưu nhiều lượt dưới cùng một thư mục với tên `run-*`, dùng `python3 docker/summarize-measurements.py <thu_muc_thi_nghiem>` để tạo `runs.csv`, `distribution.csv` và `loss.csv`. P95 của RTT được tính từ từng gói ping, còn p95 của throughput được tính từ các lượt iPerf3.

Dashboard tự tính bảng Phân bố cho một lượt mới từ các khoảng iPerf3 và từng gói ping, gồm số mẫu, min, trung vị, trung bình, P95 và max. Khi chọn một lượt thuộc thí nghiệm có `distribution.csv`, bảng dùng thống kê của toàn bộ các lượt trong thí nghiệm đó. Hai kiểu mẫu được ghi rõ trên giao diện và không nên gộp để so sánh P95 trực tiếp.

PCF cấp slice `000001` với 5QI 8 và AMBR 40 Mbps, slice `000002` với 5QI 9 và AMBR 10 Mbps. UPF áp dụng cùng các mức 40/10 Mbps bằng `tc` để tạo điều kiện đo tái lập. 5QI và AMBR là chính sách 5G; giới hạn `tc` là phần mô phỏng điểm nghẽn trên UPF. RTT trong CSV là ping trong Docker lúc không tải và lúc đang chạy downlink, không phải cam kết độ trễ của 5QI hay phép đo vô tuyến thực. Nếu kiểm tra thất bại, xem `docker compose ps -a` và `docker compose logs subscriber-init amf smf1 smf2 upf1 upf2 gnb ue1 ue2`. Khi dùng volume MongoDB cũ, kiểm tra thuê bao hiện có trước khi sửa; job không xóa dữ liệu.

Các kịch bản Docker Compose khác và hướng dẫn build nằm trong [docker/open5gs/README.md](docker/open5gs/README.md). Giấy phép và thông báo bản quyền của từng mã nguồn nằm trong thư mục tương ứng.

## Dashboard demo

Trên máy chạy Docker, cài phụ thuộc Python và khởi động dashboard cục bộ:

```bash
python3 -m venv .venv
.venv/bin/pip install -r demo/requirements.txt
.venv/bin/python demo/server.py --port 8765
```

Mở `http://127.0.0.1:8765`. Dashboard chỉ nghe trên loopback; các nút Khởi động, Kết nối lại, Kiểm tra kết nối, Chạy đo và Dừng gọi đúng các lệnh Compose/script ở trên. Bảng Toàn bộ log ngay dưới các nút hiển thị output thao tác và log của mọi service Docker, giữ 800 dòng gần nhất trong phiên dashboard; có thể lọc theo nguồn. Kết nối lại khởi động lại gNB và hai UE rồi kiểm tra tunnel, hữu ích khi phiên trong UPF hết hiệu lực sau thời gian dài. Màn hình Kết quả đo đọc `results/` trên máy, cho chọn lượt đo, xem nội dung và tải file bằng chứng. Màn hình Nhật ký xem 100 dòng cuối của từng dịch vụ. Trạng thái PDU trên card là bản ghi tại thời điểm đo; tình trạng kết nối hiện tại được xác nhận bằng nút Kiểm tra kết nối. Dừng mô hình giữ nguyên volume MongoDB.
