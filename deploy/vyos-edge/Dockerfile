# CatClaw-VyOS Edge Border container (linux/amd64).
# Runs the VyOS Edge dashboard/API (:8443 TLS), FastMCP server (:8765), and syslog/SNMP/NetFlow listeners.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    tini ca-certificates openssh-client procps tshark curl \
 && rm -rf /var/lib/apt/lists/*

COPY mcp-servers/vyos-edge-mcp/requirements.txt /tmp/req.txt
RUN pip install -r /tmp/req.txt supervisor python-multipart itsdangerous

COPY mcp-servers/vyos-edge-mcp /opt/catclaw/vyos-edge-mcp
COPY mcp-servers/ccnp-mcp /opt/catclaw/ccnp-mcp
COPY deploy/vyos-edge/chat-dist /opt/catclaw/vyos-edge-chat
COPY deploy/vyos-edge/viz-dist /opt/catclaw/vyos-edge-viz
COPY deploy/vyos-edge/supervisord.conf /etc/catclaw/supervisord.conf
COPY deploy/vyos-edge/entrypoint.sh /usr/local/bin/entrypoint.sh
COPY deploy/vyos-edge/make_selfsigned.py /usr/local/bin/make_selfsigned.py

RUN chmod 0755 /usr/local/bin/entrypoint.sh \
 && useradd -r -u 10001 -m catclaw \
 && mkdir -p /var/lib/netclaw \
 && chown -R catclaw:catclaw /var/lib/netclaw

ENV NETCLAW_EDGE_DATA=/var/lib/netclaw \
    SYSLOG_PORT=5514 \
    SNMPTRAP_PORT=5162 \
    NETCLAW_EDGE_FLOW_PORT=2055 \
    PYTHONPATH=/opt/catclaw/vyos-edge-mcp:/opt/catclaw/ccnp-mcp \
    CCNP_MCP_TRANSPORT=http \
    CCNP_MCP_HOST=0.0.0.0 \
    CCNP_MCP_PORT=8766 \
    NETCLAW_EDGE_CHAT_DIST=/opt/catclaw/vyos-edge-chat \
    NETCLAW_EDGE_VIZ_DIST=/opt/catclaw/vyos-edge-viz

EXPOSE 8443/tcp 8765/tcp 8766/tcp 5514/udp 5162/udp 2055/udp
VOLUME /var/lib/netclaw
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
