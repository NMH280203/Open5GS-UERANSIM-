# Open5GS-UERANSIM-

Mã nguồn Open5GS, UERANSIM và cấu hình Docker Compose cho mô hình 5G Core với hai network slice.

## Cấu trúc

```text
open5gs/                         Mã nguồn Open5GS 2.8.0
UERANSIM/                        Mã nguồn UERANSIM 3.3.0
docker/open5gs/                  Dockerfiles, Helm và các kịch bản Compose
docker/setup-lab.sh              Script dựng và kiểm tra lab từ source local
configs/network-slicing/         Cấu hình 5G Core, gNB và hai UE
docker-compose.yml               Điểm chạy Compose cho hai slice
```

Kịch bản hai slice build image `open5gs-local:2.8.0` từ `open5gs/` và `ueransim-local:3.3.0` từ `UERANSIM/`. Các kịch bản khác trong `docker/open5gs/` vẫn dùng cấu hình build và image riêng của chúng. Máy chạy cần Docker với Linux containers, SCTP và thiết bị TUN; trên macOS, hai tiến trình chạy trong máy ảo Linux của Docker Desktop.

## Kiến trúc

UERANSIM chạy hai UE và một gNB mô phỏng. Open5GS chạy các chức năng mạng lõi 5G trong các container riêng. Hai slice chia sẻ gNB, AMF và các chức năng quản lý chung, nhưng có cặp SMF/UPF riêng. `open5gs` là mạng Docker cho các giao diện Core, N2 và N3; `data` là mạng phía sau UPF, chứa máy đo iPerf3 tại `10.77.0.10`.

```mermaid
flowchart LR
    UE1[UE1<br/>SD 000001] -->|Liên kết vô tuyến mô phỏng| GNB[gNB UERANSIM]
    UE2[UE2<br/>SD 000002] -->|Liên kết vô tuyến mô phỏng| GNB
    GNB -->|N2 / NGAP| AMF[AMF]
    AMF --- CORE[NRF, NSSF<br/>AUSF, UDM, UDR, PCF<br/>MongoDB]
    AMF -->|Điều khiển phiên| SMF1[SMF1]
    AMF -->|Điều khiển phiên| SMF2[SMF2]
    SMF1 -->|N4 / PFCP| UPF1[UPF1<br/>10.45.0.0/16]
    SMF2 -->|N4 / PFCP| UPF2[UPF2<br/>10.46.0.0/16]
    GNB -->|N3 / GTP-U: slice 000001| UPF1
    GNB -->|N3 / GTP-U: slice 000002| UPF2
    UPF1 -->|N6| TEST[iPerf3 server<br/>10.77.0.10]
    UPF2 -->|N6| TEST
```

| Thành phần | Vai trò trong mô hình |
| --- | --- |
| UE và gNB (UERANSIM) | UE chọn S-NSSAI và yêu cầu PDU session; gNB nối UE mô phỏng với Core qua N2 và chuyển lưu lượng người dùng qua N3. Không có sóng vô tuyến thật. |
| AMF, AUSF, UDM, UDR, MongoDB | AMF xử lý đăng ký và điều khiển truy nhập. AUSF/UDM/UDR dùng thông tin thuê bao trong MongoDB để xác thực và cung cấp dữ liệu đăng ký. |
| NRF và NSSF | NRF hỗ trợ các chức năng Core tìm nhau; NSSF cung cấp thông tin chọn slice. AMF tìm SMF phù hợp với S-NSSAI và DNN được yêu cầu. |
| PCF | Cấp chính sách phiên, gồm 5QI, ARP và AMBR cho từng slice. |
| SMF1/SMF2 và UPF1/UPF2 | SMF thiết lập phiên và điều khiển UPF bằng PFCP trên N4. UPF chuyển gói giữa đường hầm N3 và mạng dữ liệu N6. |
| `test-server` | Đích ping và iPerf3 để kiểm tra kết nối, throughput và RTT qua đường dữ liệu UE. |

### Nguyên lý hoạt động

1. Docker Compose khởi động MongoDB và các chức năng Core. `subscriber-init` chạy sau khi MongoDB sẵn sàng, tạo hai thuê bao mẫu nếu chưa tồn tại; dữ liệu được giữ trong volume Docker.
2. gNB kết nối AMF qua N2 và công bố hai S-NSSAI. UE1 yêu cầu `SST=1, SD=000001`; UE2 yêu cầu `SST=1, SD=000002`. Cả hai dùng PLMN `001/01`, TAC `1` và DNN `internet`.
3. Khi UE đăng ký, AMF phối hợp với các chức năng xác thực và dữ liệu thuê bao. Sau khi đăng ký thành công, mỗi UE yêu cầu PDU session theo slice của mình. Core chọn SMF1 cho `000001` hoặc SMF2 cho `000002`; từng SMF điều khiển UPF tương ứng qua N4.
4. PCF trả chính sách cho phiên: slice `000001` có 5QI 8, ARP 6, AMBR 40 Mbps; slice `000002` có 5QI 9, ARP 9, AMBR 10 Mbps. UE1 nhận IP từ `10.45.0.0/16`, UE2 từ `10.46.0.0/16` và mỗi UE tạo interface `uesimtun0`.
5. Gói từ `uesimtun0` đi qua gNB, đường hầm GTP-U trên N3, UPF của slice rồi đến `test-server` trên mạng `data`. Chiều về đi ngược lại. Script đo ràng buộc lưu lượng vào IP UE để phép thử đi qua đường hầm này, không đi thẳng qua mạng Docker của container UE.

Hai UPF còn dùng `tc` để tạo giới hạn 40/10 Mbps trong lab. Đây là cơ chế mô phỏng điểm nghẽn phục vụ phép đo, tách biệt với chính sách 5QI/AMBR của PCF; 5QI không tự tạo ra độ trễ vô tuyến thực trong UERANSIM.

## Hai network slice

| UE | S-NSSAI | Đường phiên | Mạng IP | 5QI / ARP | AMBR hai chiều |
| --- | --- | --- | --- | --- | --- |
| UE1 | `SST 1 / SD 000001` | SMF1 → UPF1 | `10.45.0.0/16` | 8 / 6 | 40 Mbps |
| UE2 | `SST 1 / SD 000002` | SMF2 → UPF2 | `10.46.0.0/16` | 9 / 9 | 10 Mbps |

Cấu hình đang dùng nằm tại `configs/network-slicing/`. MongoDB được tạo bởi Compose; job `subscriber-init` tự thêm hai IMSI mẫu nếu chúng chưa tồn tại. Job báo lỗi và không sửa dữ liệu nếu một IMSI đã tồn tại với khóa hoặc slice khác. Xem thêm [tài liệu network slicing](docker/open5gs/docs/deployments/network-slicing.md).

### Cài đặt lặp lại được

Máy chạy cần Docker Engine hoặc Docker Desktop với Linux containers, Docker Compose plugin và `jq`. Docker phải hỗ trợ SCTP và thiết bị TUN trong môi trường Linux. Cần kết nối Internet trong lần đầu để tải image Ubuntu/MongoDB và các gói build; lần build Open5GS/UERANSIM đầu tiên có thể mất vài phút. Python 3 chỉ cần khi chạy dashboard hoặc tổng hợp nhiều lượt đo.

Sau khi clone repo, từ thư mục gốc chạy một lệnh:

```bash
bash docker/setup-lab.sh
```

Script kiểm tra điều kiện máy và cấu hình Compose, build image từ `open5gs/` và `UERANSIM/`, khởi động MongoDB/Core/gNB/UE, rồi ping qua tunnel của cả hai UE. Nếu kiểm tra ban đầu thất bại vì thứ tự khởi động, script kết nối lại gNB và UE một lần. Kết thúc thành công khi thấy `user-plane connectivity OK` cho cả UE1 và UE2. Có thể chạy lại cùng lệnh sau khi sửa mã nguồn hoặc khởi động lại máy; script không xóa volume MongoDB và `subscriber-init` không tạo thuê bao trùng. File `docker/open5gs/.env` đã có `MONGODB_VERSION=8.0`; giá trị mẫu `DOCKER_HOST_IP` không được dùng bởi kịch bản hai slice nội bộ này.

Các lệnh tương đương khi muốn chạy từng bước:

```bash
docker compose config --quiet
docker compose build nrf gnb
docker compose up -d
bash docker/check-slices.sh
IPERF_DURATION=15 bash docker/measure-slices.sh
docker compose logs ue1 ue2
docker compose down
```

`docker compose down` giữ dữ liệu thuê bao; không thêm `-v` nếu muốn giữ volume MongoDB. Nếu UE đã nhận IP nhưng ping không thành công, chạy `bash docker/reconnect-slices.sh` rồi kiểm tra lại.

`check-slices.sh` đợi mỗi UE nhận IP qua `uesimtun0` rồi ping container đo kiểm qua tunnel. `measure-slices.sh` chạy 20 gói ping lúc không tải, iPerf3 uplink/downlink và ping trong khi downlink có tải cho từng slice; lưu trạng thái PDU session, ping, JSON và CSV vào thư mục `results/run-<timestamp>/`. Tăng thời gian bằng `IPERF_DURATION=60`; chạy script nhiều lần để so sánh độ biến thiên. Máy host cần `jq` để tạo CSV.

Khi đã lưu nhiều lượt dưới cùng một thư mục với tên `run-*`, dùng `python3 docker/summarize-measurements.py <thu_muc_thi_nghiem>` để tạo `runs.csv`, `distribution.csv` và `loss.csv`. P95 của RTT được tính từ từng gói ping, còn p95 của throughput được tính từ các lượt iPerf3.

Dashboard tự tính bảng Phân bố cho một lượt mới từ các khoảng iPerf3 và từng gói ping, gồm số mẫu, min, trung vị, trung bình, P95 và max. Khi chọn một lượt thuộc thí nghiệm có `distribution.csv`, bảng dùng thống kê của toàn bộ các lượt trong thí nghiệm đó. Hai kiểu mẫu được ghi rõ trên giao diện và không nên gộp để so sánh P95 trực tiếp.

RTT trong CSV là ping trong Docker lúc không tải và lúc đang chạy downlink, không phải cam kết độ trễ của 5QI hay phép đo vô tuyến thực. Nếu kiểm tra thất bại, xem `docker compose ps -a` và `docker compose logs subscriber-init amf smf1 smf2 upf1 upf2 gnb ue1 ue2`. Khi dùng volume MongoDB cũ, kiểm tra thuê bao hiện có trước khi sửa; job không xóa dữ liệu.

Các kịch bản Docker Compose khác và hướng dẫn build nằm trong [docker/open5gs/README.md](docker/open5gs/README.md). Giấy phép và thông báo bản quyền của từng mã nguồn nằm trong thư mục tương ứng.

## Dashboard demo

Trên máy chạy Docker, cài phụ thuộc Python và khởi động dashboard cục bộ:

```bash
python3 -m venv .venv
.venv/bin/pip install -r demo/requirements.txt
.venv/bin/python demo/server.py --port 8765
```

Mở `http://127.0.0.1:8765`. Dashboard chỉ nghe trên loopback; các nút Khởi động, Kết nối lại, Kiểm tra kết nối, Chạy đo và Dừng gọi đúng các lệnh Compose/script ở trên. Bảng Toàn bộ log ngay dưới các nút hiển thị output thao tác và log của mọi service Docker, giữ 800 dòng gần nhất trong phiên dashboard; có thể lọc theo nguồn. Kết nối lại khởi động lại gNB và hai UE rồi kiểm tra tunnel, hữu ích khi phiên trong UPF hết hiệu lực sau thời gian dài. Màn hình Kết quả đo đọc `results/` trên máy, cho chọn lượt đo, xem nội dung và tải file bằng chứng. Màn hình Nhật ký xem 100 dòng cuối của từng dịch vụ. Trạng thái PDU trên card là bản ghi tại thời điểm đo; tình trạng kết nối hiện tại được xác nhận bằng nút Kiểm tra kết nối. Dừng mô hình giữ nguyên volume MongoDB.
