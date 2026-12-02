# Checklist de aceite — ixBrowser Bridge v1

Baseado na seção 13 do PRD. Marque após validar na máquina com ixBrowser.

## Automatizado (sem ixBrowser)

Rodar `pytest -q` (suite verde na implementação v1). Cobre:

- [x] Auth: sem `x-api-key` → 401 `unauthorized`
- [x] `ixbrowser.host` fora do loopback → 403 `host_not_allowed`
- [x] URL com esquema inválido → 400 `invalid_request`
- [x] Campo `actions` rejeitado na v1
- [x] Health exige auth; com ixBrowser fechado → `degraded`
- [x] `POST /v1/render` sem Local API → `ixbrowser_unavailable` (503)
- [x] Detecção genérica de captcha/bloqueio por padrões
- [x] Mapeamento HTTP dos códigos de erro do PRD

## Manual (com ixBrowser + perfil válido)

Pré-requisitos: app aberto, Local API on, `BRIDGE_API_KEY` no `.env`, Bridge em `127.0.0.1:8787`.

```powershell
$H=@{ "x-api-key" = "<sua-chave>"; "Content-Type"="application/json" }
```

1. **Render PDP ML**
   ```powershell
   Invoke-RestMethod -Method POST http://127.0.0.1:8787/v1/render -Headers $H -Body (@{
     url = "https://produto.mercadolivre.com.br/<PDP>"
     ixbrowser = @{ profile_id = 1; host = "127.0.0.1"; port = 53200; wait_ms_after_load = 4000 }
   } | ConvertTo-Json -Depth 5)
   ```
   - [ ] `ok: true`, `html` preenchido, `final_url`, `title`, `elapsed_ms`, `profile_id`

2. **Host inválido** — já coberto por teste; revalidar se quiser.

3. **Captcha** — forçar página de verificação ou ajustar padrões temporariamente.
   - [ ] `error.code = captcha`, HTTP 422, sem `html`, com `screenshot_b64`

4. **Fila do perfil** — duas chamadas paralelas no mesmo `profile_id` com `queue_wait_ms` baixo.
   - [ ] Uma completa; a outra pode retornar `profile_busy` se exceder a espera

5. **Idle close** — reduzir `idle_close_minutes` na config, esperar.
   - [ ] Perfil some de `open_profiles` no health

6. **ixBrowser fechado**
   - [ ] `GET /v1/health` → `degraded` / `ixbrowser_reachable: false`
   - [ ] `POST /v1/render` → `ixbrowser_unavailable` (503)

7. **Auth**
   - [ ] Sem key → 401; sem service token no túnel → barrado no Cloudflare

8. **Serviços Windows**
   - [ ] Bridge e cloudflared sobem no boot e reiniciam após kill

9. **Logs**
   - [ ] Rotacionam em `logs/`; sem HTML/cookies/chaves
