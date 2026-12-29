# GNS3 Setup Guide for CatClaw-VyOS

This guide explains how to run the **`catclaw/vyos:rolling`** Docker router image (and optionally **`catclaw/vyos-edge:latest`**) inside **GNS3**.

---

## 1. Build the Local Docker Images

On the host running your **GNS3 Server** (local Linux machine or GNS3 VM):

```bash
# Build official VyOS Rolling Docker image (`catclaw/vyos:rolling`)
./deploy/vyos-docker/build-vyos-docker.sh

# (Optional) Supply an existing local VyOS ISO instead of downloading:
# ./deploy/vyos-docker/build-vyos-docker.sh --iso /path/to/vyos-rolling-amd64.iso

# Build CatClaw-VyOS Edge Border image (`catclaw/vyos-edge:latest`)
./deploy/vyos-edge/build.sh
```

Verify both images exist in Docker:

```bash
docker images 'catclaw/*'
```

---

## 2. Import the VyOS Docker Appliance into GNS3

### Option A: Import `.gns3a` Template (Recommended)
1. In GNS3, click **File -> Import Appliance**.
2. Select [`deploy/vyos-docker/vyos-catclaw.gns3a`](../deploy/vyos-docker/vyos-catclaw.gns3a).
3. Choose **Run the appliance on your local computer** (or GNS3 VM where you built `catclaw/vyos:rolling`).
4. Finish the wizard — **VyOS-Rolling-CatClaw** appears under **Routers**.

### Option B: Manual Docker Template
1. **Edit -> Preferences -> Docker -> Docker containers -> New**
2. Select **Existing image**: `catclaw/vyos:rolling`
3. Name: `VyOS-Rolling-CatClaw`
4. Adapters: `8` (`eth0` = management, `eth1`–`eth7` = lab links)
5. Start command: `/sbin/init`
6. Console type: `telnet`
7. Environment variables:
   ```
   VYOS_HOSTNAME=vyos-gns3
   VYOS_API_KEY=catclaw-lab-api-key-change-me
   ```

> **Important (cgroupv2 / systemd in GNS3 Docker):**
> VyOS boots with `systemd` (`/sbin/init`). GNS3's Docker runtime automatically grants `NET_ADMIN` and privileged capabilities for Docker router containers on Linux, and if your host uses **cgroup v2** ensure your GNS3 server runs Docker 24+ (or mount `/lib/modules:/lib/modules:ro` if you need extra netfilter/WireGuard kernel modules).

---

## 3. Recommended GNS3 Topology Layout

```
  [ GNS3 NAT / Cloud ]
           |
         eth0  (DHCP or static mgmt IP, e.g. 192.168.122.10/24)
    [ VyOS-R1 (Docker) ] --- eth1 (10.10.12.1/30) --- eth1 (10.10.12.2/30) --- [ VyOS-R2 (Docker) ]
```

- **`eth0`**: Management interface (DHCP by default, or set `VYOS_MGMT_IP=x.x.x.x/24` in the node's environment).
- **Default credentials:** `vyos` / `vyos` (SSH on port `22`, VyOS HTTPS REST API on port `443`).
- **Accessing VyOS CLI in GNS3:** Open the node console and run `su - vyos` (or SSH directly to `eth0`).

---

## 4. Connecting CatClaw-VyOS to Your GNS3 VyOS Nodes

### Run CatClaw-VyOS on your Host (pointing into GNS3 NAT/Cloud)
Copy `.env.example` to `.env`, set `VYOS_HOST` to your GNS3 VyOS router's `eth0` IP, and start CatClaw:

```bash
cp .env.example .env && chmod 600 .env
# Edit VYOS_HOST and VYOS_API_URL in .env
./scripts/catclaw-vyos.sh up
```

### Or Drop CatClaw-VyOS Directly Into GNS3
Import [`deploy/vyos-edge/catclaw-edge.gns3a`](../deploy/vyos-edge/catclaw-edge.gns3a) into GNS3, connect it to the same management switch as your VyOS nodes, and set `VYOS_HOST` in its node environment.

---

## 5. Automating GNS3 with `gns3-mcp-server`

Register `gns3` from [`config/catclaw-mcp.json`](../config/catclaw-mcp.json) with `GNS3_URL=http://127.0.0.1:3080` so your agent can create projects, instantiate `VyOS-Rolling-CatClaw` nodes, link interfaces, take snapshots, and run packet captures directly alongside `vyos-edge` tools.
