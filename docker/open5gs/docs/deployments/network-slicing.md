# Overview of the network slicing deployment

![Overview of the network-slicing deployment](../../misc/diagrams/network-slicing.png)

The `network-slicing` deployment is prepared to work with internal gNBs (and UEs), only exposing the MongoDB database using `TCP port 27017`.

The configuration files for this deployment are in [`configs/network-slicing/`](../../../../configs/network-slicing/).

This example is based on [s5uishida snssai upf sample](https://github.com/s5uishida/open5gs_5gc_ueransim_snssai_upf_sample_config).

In this repository, the `network-slicing` deployment builds Open5GS 2.8.0 and UERANSIM 3.3.0 from the local `open5gs/` and `UERANSIM/` source trees. Run `docker compose build nrf gnb` and `docker compose up -d` from the repository root. MongoDB and a one-shot `subscriber-init` service are started by Compose.

This deployment connects two UERANSIM UEs (UE1 and UE2) to a UERANSIM gNB. The UEs are configured to select two different network slices, both present on the Open5GS 5G Core configuration files.

### UE1 configuration:
```yaml
dnn: internet
sst: 1
sd: 000001
```

### UE2 configuration:
```yaml
dnn: internet
sst: 1
sd: 000002
```

When this configuration is received in the 5G Core, the AMF uses it to select the appropiate SMF.

SMF1 is configured to serve the `sst: 1` and `sd: 000001`.

SMF1 is connected to UPF1, serving IP addresses at the DNN `internet` from the pool `10.45.0.0/16`.

SMF2 is configured to serve the `sst: 1` and `sd: 000002`.

SMF2 is connected to UPF2, serving IP addresses at the DNN `internet` from the pool `10.46.0.0/16`.

## Succesful operation

The `subscriber-init` service adds the two sample UEs if they are missing. It fails without changing an existing subscriber whose credentials or slice do not match. `UE1` should receive an address in `10.45.0.0/16` and `UE2` in `10.46.0.0/16`. Run `bash docker/check-slices.sh` from the repository root to check both PDU sessions and user-plane connectivity. The PCF policy assigns 5QI 8 and 40 Mbps AMBR to SD `000001`, and 5QI 9 and 10 Mbps AMBR to SD `000002`. Run `bash docker/measure-slices.sh` to save ping and bidirectional iPerf3 results under `results/`.
