# Cloudflare Tunnel + Access

A Bridge escuta **apenas** em `127.0.0.1:8787`. O túnel aponta para a Bridge — **nunca** para a porta da Local API do ixBrowser (`53200`).

## 1. Instalar cloudflared

Baixe o instalador Windows em https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/ e autentique:

```powershell
cloudflared tunnel login
cloudflared tunnel create ixbrowser-bridge
```

## 2. Configurar o túnel

Exemplo de `%USERPROFILE%\.cloudflared\config.yml`:

```yaml
tunnel: <TUNNEL_ID>
credentials-file: C:\Users\<user>\.cloudflared\<TUNNEL_ID>.json

ingress:
  - hostname: bridge.seu-dominio.com
    service: http://127.0.0.1:8787
  - service: http_status:404
```

Roteie o DNS:

```powershell
cloudflared tunnel route dns ixbrowser-bridge bridge.seu-dominio.com
```

## 3. Serviço Windows

```powershell
cloudflared service install
```

O serviço sobe com a máquina e reinicia em falha.

## 4. Cloudflare Access (service token)

1. No Zero Trust: Access → Applications → Self-hosted para `bridge.seu-dominio.com`.
2. Policy que aceite apenas o **Service Token** da OmniLink.
3. A OmniLink envia:
   - `CF-Access-Client-Id`
   - `CF-Access-Client-Secret`
   - `x-api-key` (segunda barreira, validada pela Bridge)

## 5. Checklist pós-reboot

- [ ] Windows sem suspensão automática na máquina da Bridge
- [ ] ixBrowser aberto, logado, **Local API habilitada**
- [ ] Serviço `IxBrowserBridge` Running
- [ ] Serviço `cloudflared` Running
- [ ] `GET /v1/health` com `x-api-key` retorna `status: ok` e `ixbrowser_reachable: true`