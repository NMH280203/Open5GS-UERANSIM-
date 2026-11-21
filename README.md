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
docker compose logs ue1 ue2
docker compose down
```

`check-slices.sh` đợi mỗi UE nhận IP qua `uesimtun0` rồi ping container `test-server` qua tunnel. Nếu kiểm tra thất bại, xem `docker compose ps -a` và `docker compose logs subscriber-init amf smf1 smf2 upf1 upf2 gnb ue1 ue2`. Khi dùng volume MongoDB cũ, kiểm tra thuê bao hiện có trước khi sửa; job không xóa dữ liệu. Kịch bản này mới xác nhận kết nối hai slice, chưa cấu hình QoS khác nhau hoặc đo hiệu năng.

Các kịch bản Docker Compose khác và hướng dẫn build nằm trong [docker/open5gs/README.md](docker/open5gs/README.md). Giấy phép và thông báo bản quyền của từng mã nguồn nằm trong thư mục tương ứng.
