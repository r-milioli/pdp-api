# PRD — ixBrowser Bridge (nome provisório)

**Versão:** 1.0 (rascunho para revisão)
**Data:** 01/12/2026
**Autor:** ABC
**Status:** Decisões fechadas em conversa; valores marcados como *ajustável* ou *a validar* devem ser revisados antes da implementação.

---

## 1. Visão geral

A **ixBrowser Bridge** é um serviço pequeno, em Python (FastAPI), que roda **na mesma máquina Windows do ixBrowser** e funciona como ponte entre a **OmniLink API** (hospedada na VPS) e o navegador antidetect.

Ela recebe da OmniLink uma URL e os dados do perfil do ixBrowser, abre a página nesse perfil, e devolve o **HTML renderizado** (mais metadados e diagnóstico). A extração dos dados (seletores, parsing) continua **na OmniLink**.

A Bridge é exposta externamente por **Cloudflare Tunnel**, protegida por **Cloudflare Access + chave de API**, e é usada por **um único consumidor**: a OmniLink.

## 2. Contexto e problema

- A OmniLink API faz scraping de listas e páginas de produto (PDP) do Mercado Livre e da Amazon via Playwright, e usa a Shopee Open API para a Shopee.
- O Mercado Livre passou a **bloquear o acesso ao PDP** feito pelo Playwright puro da OmniLink (o comportamento atual é a página pedir captcha).
- Já existe na OmniLink o endpoint `/product/ixbrowser`, que abre um perfil do ixBrowser pela Local API e controla a página por Playwright via CDP.
- **Limitação atual:** esse endpoint exige que o app ixBrowser esteja aberto **no mesmo host do worker Celery**. Como a OmniLink roda na VPS e o ixBrowser roda na máquina local, falta uma conexão entre os dois.
- A Local API do ixBrowser responde em loopback (`127.0.0.1`) e **não deve ser exposta** na internet. Por isso o túnel aponta para a Bridge, nunca para a porta do ixBrowser.

## 3. Objetivos e não objetivos

### Objetivos (v1)
1. Permitir que a OmniLink obtenha o HTML renderizado de um **PDP** usando um perfil do ixBrowser que roda na máquina local.
2. Manter compatível o objeto `ixbrowser` que a OmniLink já envia hoje.
3. Falhar de forma **rápida e explícita** em captcha, bloqueio e indisponibilidade, para que a OmniLink decida e alerte.
4. Ser simples de operar: serviços do Windows que sobem com a máquina, logs com rotação e health check.

### Não objetivos (v1)
- Extração de dados (seletores, parsing, normalização): fica na OmniLink.
- Páginas de lista e paginação (ver roadmap, seção 14).
- Multiusuário, cotas, painel, billing: o consumidor é um só.
- Notificações próprias (Telegram, webhook): os alertas ficam com a OmniLink.
- Resolução de captcha. Captcha é tratado como falha.
- Conhecimento específico de marketplace (a Bridge é genérica).

## 4. Arquitetura

```
OmniLink (VPS)
   │  HTTPS + CF-Access-Client-Id/Secret + x-api-key
   ▼
Cloudflare (Access) ──► Cloudflare Tunnel (cloudflared, serviço Windows)
                                   │
                                   ▼
                    ixBrowser Bridge (FastAPI, 127.0.0.1:<porta>)
                                   │  HTTP (Local API)       │  CDP (Playwright)
                                   ▼                         ▼
                      ixBrowser Local API  ───────►  Perfil aberto (Chromium)
                         127.0.0.1:53200
```

**Fluxo de uma chamada `POST /v1/render`:**
1. A OmniLink envia a URL e o objeto `ixbrowser`.
2. A Bridge autentica a chamada e valida o `host` (somente loopback).
3. Entra na fila do perfil solicitado (um job por vez por perfil).
4. Se o perfil não estiver aberto, abre pela Local API; se já estiver aberto, reaproveita.
5. Conecta por Playwright via CDP, navega até a URL, aguarda `wait_ms_after_load`.
6. Detecta captcha/bloqueio. Se houver, devolve erro tipado com captura de tela.
7. Caso contrário, devolve o HTML renderizado e os metadados.
8. O perfil permanece aberto e é fechado por inatividade.

## 5. Decisões tomadas

| Tema | Decisão |
|---|---|
| Hospedagem | Bridge local, na máquina Windows do ixBrowser |
| Exposição externa | Cloudflare Tunnel apontando só para a Bridge |
| Linguagem/framework | Python + FastAPI |
| Consumidor | Somente a OmniLink |
| Responsabilidade | Bridge renderiza e devolve HTML; OmniLink extrai (Opção A) |
| Escopo inicial | Apenas PDP; contrato preparado para lista e paginação |
| Modelo de chamada | Síncrono, sem estado, sem fila de jobs própria (a OmniLink já tem tasks/Celery/retry) |
| Escolha do perfil | A OmniLink envia o objeto `ixbrowser` com `profile_id` |
| Ciclo de vida do perfil | Mantido aberto; fechado por inatividade |
| Captcha/bloqueio | Falha rápida, erro tipado, sem retry no mesmo perfil |
| Alertas | Ficam com a OmniLink (a Bridge não tem notificador) |
| Resposta | HTML + metadados + diagnóstico + captura de tela (conforme regras da seção 6) |
| Autenticação | Cloudflare Access (service token) + `x-api-key` |
| Operação | Serviços do Windows (NSSM), logs com rotação, health check |

## 6. Contrato da API

Base: `/v1`. Formato: JSON. Todas as rotas exigem autenticação (seção 8), exceto o que for decidido em contrário na implementação.

### 6.1 `POST /v1/render`

**Cabeçalhos**
- `x-api-key: <chave>`
- `CF-Access-Client-Id` / `CF-Access-Client-Secret` (validados pelo Cloudflare Access, na borda)
- `X-Request-Id: <opcional>` (se ausente, a Bridge gera um)

**Corpo da requisição**

```json
{
  "url": "https://produto.mercadolivre.com.br/MLB-0000000000-exemplo",
  "ixbrowser": {
    "profile_id": 1,
    "host": "127.0.0.1",
    "port": 53200,
    "load_extensions": true,
    "load_profile_info_page": false,
    "wait_ms_after_load": 4000
  },
  "timeout_ms": 45000,
  "wait_until": "domcontentloaded",
  "screenshot": false
}
```

| Campo | Tipo | Obrigatório | Descrição |
|---|---|---|---|
| `url` | string | sim | URL http/https a renderizar |
| `ixbrowser.profile_id` | int | sim | Perfil do ixBrowser a usar |
| `ixbrowser.host` | string | não (padrão `127.0.0.1`) | **Somente loopback** (`127.0.0.1`, `localhost`, `::1`). Outro valor é rejeitado |
| `ixbrowser.port` | int | não (padrão `53200`) | Porta da Local API |
| `ixbrowser.load_extensions` | bool | não | Repassado à abertura do perfil |
| `ixbrowser.load_profile_info_page` | bool | não | Repassado à abertura do perfil |
| `ixbrowser.wait_ms_after_load` | int (ms) | não (padrão 4000) | Espera após o carregamento, antes de capturar o HTML |
| `timeout_ms` | int (ms) | não (padrão 45000) | Timeout de navegação (limitado pelo teto total da seção 9) |
| `wait_until` | string | não (padrão `domcontentloaded`) | Evento de carregamento do Playwright (`load`, `domcontentloaded`, `networkidle`) |
| `screenshot` | bool | não (padrão `false`) | Pede captura de tela também em caso de sucesso |
| `actions` | array | **reservado (v2)** | Ações opcionais (rolar, clicar, esperar seletor). Na v1, se enviado, é rejeitado com `invalid_request` |

**Resposta de sucesso (HTTP 200)**

```json
{
  "ok": true,
  "request_id": "b6f1...",
  "profile_id": 1,
  "final_url": "https://produto.mercadolivre.com.br/MLB-0000000000-exemplo",
  "http_status": 200,
  "title": "Título da página",
  "html": "<!DOCTYPE html>...",
  "screenshot_b64": null,
  "diagnostics": {
    "captcha_detected": false,
    "blocked": false
  },
  "elapsed_ms": 8123
}
```

- `screenshot_b64` só vem preenchido em sucesso se `screenshot: true` foi pedido (JPEG, qualidade reduzida, em base64).

**Resposta de erro**

Em caso de captcha ou bloqueio **não há HTML**; vem o erro tipado e a captura de tela automática:

```json
{
  "ok": false,
  "request_id": "b6f1...",
  "profile_id": 1,
  "error": {
    "code": "captcha",
    "message": "Página de verificação/captcha detectada",
    "retryable": false
  },
  "final_url": "https://...",
  "http_status": 200,
  "title": "...",
  "diagnostics": { "captcha_detected": true, "blocked": false },
  "screenshot_b64": "/9j/4AAQ...",
  "elapsed_ms": 6400
}
```

**Códigos de erro e mapeamento HTTP** (proposta, *ajustável*)

| `error.code` | HTTP | `retryable` | Quando |
|---|---|---|---|
| `invalid_request` | 400 | não | Corpo inválido, URL inválida, campo reservado enviado |
| `unauthorized` | 401 | não | `x-api-key` ausente ou inválida |
| `host_not_allowed` | 403 | não | `ixbrowser.host` fora do loopback |
| `captcha` | 422 | **não** (no mesmo perfil) | Captcha/verificação detectado |
| `blocked` | 422 | **não** (no mesmo perfil) | HTTP 403/429 ou bloqueio explícito detectado |
| `profile_busy` | 429 | sim | Esperou na fila do perfil além do limite |
| `timeout` | 504 | sim | Estourou o tempo de navegação ou o teto total |
| `navigation_failed` | 502 | sim | Falha de rede/DNS/navegação |
| `html_too_large` | 502 | não | HTML acima do limite configurado |
| `profile_open_failed` | 502 | sim | A Local API não conseguiu abrir o perfil |
| `ixbrowser_unavailable` | 503 | sim | A Local API não responde (app fechado, serviço desabilitado) |
| `internal_error` | 500 | sim | Erro inesperado da Bridge |

> Captcha e bloqueio usam 422 de propósito: a Bridge processou a chamada corretamente, mas o conteúdo é inutilizável. Isso permite à OmniLink diferenciar "a página bloqueou" de "a infraestrutura caiu".

### 6.2 `GET /v1/health`

Verifica se a Bridge está de pé e se a Local API do ixBrowser responde. **Não abre perfis.**

```json
{
  "status": "ok",
  "version": "1.0.0",
  "ixbrowser_reachable": true,
  "open_profiles": [1],
  "uptime_s": 86400
}
```

`status` pode ser `ok` ou `degraded` (Bridge de pé, mas `ixbrowser_reachable: false`).

## 7. Comportamento detalhado

### 7.1 Ciclo de vida do perfil
- A Bridge abre o perfil pela Local API do ixBrowser quando a chamada chega e o perfil não está aberto.
- Após a renderização, o perfil **permanece aberto**.
- Um perfil sem uso por **N minutos** (padrão 10, *ajustável*) é fechado pela Bridge.
- Se o perfil já estiver aberto (por exemplo, aberto manualmente), a Bridge deve reaproveitá-lo sem abrir outro. **A validar:** como a Local API se comporta ao abrir um perfil que já está aberto.
- No encerramento do serviço, a Bridge fecha os perfis que ela mesma abriu.

### 7.2 Concorrência
- **Um job por vez por perfil** (lock por `profile_id`). Chamadas para o mesmo perfil entram em fila.
- Se a espera na fila passar de `queue_wait_ms` (padrão 30000), retorna `profile_busy`.
- Perfis diferentes podem rodar em paralelo, até `max_concurrent_profiles` (padrão 2, *ajustável* conforme a RAM da máquina).

### 7.3 Detecção de captcha e bloqueio
A Bridge é genérica e **não conhece marketplaces**. A detecção é limitada a sinais genéricos:
- Presença de iframes/elementos de captcha conhecidos (reCAPTCHA, hCaptcha etc.) e padrões configuráveis em URL e título.
- `http_status` 403 ou 429 na navegação principal.

A lista inicial de padrões deve ser **levantada com capturas reais** do bloqueio atual do Mercado Livre (item a validar, seção 15). Padrões ficam em arquivo de configuração, ajustáveis sem alterar código.

A detecção de "a página não é um produto" ou "faltam os dados esperados" é responsabilidade da OmniLink, que conhece os seletores.

### 7.4 Captura de tela
- **Automática** quando a resposta for erro de página (`captcha`, `blocked`, e `timeout` depois que a página carregou parcialmente).
- **Opcional em sucesso** com `screenshot: true`.
- Formato JPEG, qualidade reduzida (padrão 60, *ajustável*), em base64, para não pesar a resposta pelo túnel.

### 7.5 Retorno do HTML
- HTML da página **após** `wait_ms_after_load`, como renderizado (DOM atual).
- Limite de tamanho `max_html_bytes` (padrão 5 MB, *ajustável*); acima disso, erro `html_too_large`.

## 8. Segurança

1. **Cloudflare Access (service token)** na frente do túnel: bloqueia na borda qualquer requisição que não venha da OmniLink. A OmniLink envia `CF-Access-Client-Id` e `CF-Access-Client-Secret`.
2. **`x-api-key` própria**, validada pela Bridge (comparação em tempo constante). Segunda barreira, independente do Cloudflare.
3. **A porta da Local API (53200) nunca é exposta.** O túnel aponta apenas para a porta da Bridge.
4. **Restrição de `host`:** a Bridge só aceita `ixbrowser.host` em loopback. Qualquer outro valor é rejeitado com `host_not_allowed`, evitando que a Bridge seja usada para alcançar outros endereços da rede local. O `port` permanece configurável.
5. A Bridge escuta apenas em `127.0.0.1` (o `cloudflared` conecta localmente).
6. **Logs sem segredos:** nunca registrar chaves, tokens, cookies ou HTML completo.
7. Validação da `url`: apenas `http`/`https`. Bloquear `file://`, `chrome://` e esquemas semelhantes.

> Os perfis do ixBrowser podem conter sessões logadas. Quem controla a Bridge controla esses perfis; por isso as duas camadas de autenticação.

## 9. Operação (Windows)

### 9.1 Serviços
- **Bridge:** serviço do Windows via **NSSM**, início automático, reinício em falha.
- **cloudflared:** instalado como serviço do Windows, apontando o hostname público para a porta local da Bridge.
- **ixBrowser:** precisa estar **aberto e com a Local API habilitada** para a Bridge funcionar. Definir como garantir isso após reinício da máquina (início automático do app, login automático do Windows) — **a validar na implementação**.

### 9.2 Logs
- Arquivo em disco com **rotação** (padrão 10 MB × 5 arquivos, *ajustável*).
- Campos por chamada: `request_id`, domínio e caminho da URL, `profile_id`, resultado (`ok`/código de erro), `http_status`, `elapsed_ms`.
- Sem corpo HTML, sem cookies, sem segredos.

### 9.3 Health check
- `GET /v1/health` consultado pela OmniLink. Se a máquina cair, a OmniLink também enxerga o túnel fora do ar (erro do Cloudflare), e usa isso para alertar.

### 9.4 Configuração (arquivo local; tudo *ajustável*)

| Parâmetro | Padrão | Descrição |
|---|---|---|
| `idle_close_minutes` | 10 | Fecha o perfil sem uso |
| `nav_timeout_ms` | 45000 | Timeout de navegação (padrão) |
| `total_timeout_ms` | 60000 | Teto total de uma chamada. Mantido **abaixo de ~100 s**, para não estourar o limite do proxy do Cloudflare |
| `queue_wait_ms` | 30000 | Espera máxima na fila do perfil |
| `max_concurrent_profiles` | 2 | Perfis em paralelo |
| `max_html_bytes` | 5000000 | Tamanho máximo do HTML |
| `screenshot_quality` | 60 | Qualidade JPEG |
| `allowed_hosts` | `127.0.0.1`, `localhost`, `::1` | Hosts aceitos em `ixbrowser.host` |
| `log_max_bytes` / `log_backups` | 10 MB / 5 | Rotação de logs |
| padrões de captcha | lista inicial | URL/título/seletores, a levantar com capturas reais |

## 10. Integração com a OmniLink

Mudanças esperadas do lado da OmniLink (detalhar na implementação):
1. **Cliente HTTP da Bridge** no worker: envia `url` + objeto `ixbrowser` (como hoje) com os cabeçalhos de autenticação.
2. **Extração continua na OmniLink:** o HTML devolvido passa pelos mesmos seletores CSS (com o fallback `||`) já usados no PDP.
3. **Tratamento de erros:** mapear os códigos da seção 6 para o fluxo da OmniLink:
   - `captcha` / `blocked`: marcar a task como falha, **sem retry automático** no mesmo perfil, e **disparar o alerta**.
   - `timeout`, `navigation_failed`, `profile_busy`, `profile_open_failed`: elegíveis a retry com backoff.
   - `ixbrowser_unavailable` e falhas de túnel: alerta de máquina fora do ar.
4. **Alertas** (captcha, bloqueio, máquina fora do ar) ficam **somente na OmniLink**.
5. O endpoint `/product/ixbrowser` existente pode passar a delegar à Bridge quando o ixBrowser não estiver no mesmo host. A forma exata (novo modo, nova rota ou substituição) fica a definir.

## 11. Requisitos não funcionais

- **Latência:** com o perfil já aberto, a chamada deve ser dominada por navegação + `wait_ms_after_load` (da ordem de segundos). A abertura de perfil frio acrescenta tempo. *Meta a medir na fase de testes.*
- **Disponibilidade:** depende da máquina local, do ixBrowser aberto e do túnel. Não há redundância na v1 (ver riscos).
- **Recursos:** cada perfil aberto consome memória do Chromium; `max_concurrent_profiles` existe para limitar isso.
- **Observabilidade:** `request_id` em toda resposta e em todo log; health check.
- **Compatibilidade:** objeto `ixbrowser` idêntico ao usado hoje pela OmniLink.

## 12. Riscos e pontos de atenção

| Risco | Impacto | Mitigação |
|---|---|---|
| Captcha/bloqueio do marketplace, mesmo com ixBrowser | Alto | Falha rápida, captura de tela, alerta pela OmniLink; sem retry cego no mesmo perfil |
| Máquina local como ponto único de falha (energia, internet, sleep, ixBrowser fechado) | Alto | Desativar suspensão, início automático, health check e alerta pela OmniLink |
| Plano do ixBrowser: a Local API e as aberturas de perfil por dia podem ter limites | Médio | Manter perfis abertos (reduz aberturas); **validar o plano e os limites atuais** |
| Timeout do Cloudflare para requisições longas (~100 s) | Médio | Teto total de 60 s; chamada síncrona curta |
| Exposição indevida da Local API | Alto | Túnel só para a Bridge; `host` restrito a loopback; Bridge em `127.0.0.1` |
| Termos de uso dos marketplaces proíbem scraping automatizado | Jurídico/operacional | Avaliar a API oficial do Mercado Livre onde couber; decisão de uso é do operador |
| Mudança de front dos marketplaces quebra os seletores | Médio | Seletores ficam só na OmniLink (correção sem mexer na máquina local) |
| Consumo de memória com vários perfis abertos | Médio | `max_concurrent_profiles` e fechamento por inatividade |

## 13. Critérios de aceite (v1)

1. `POST /v1/render` com um PDP do Mercado Livre devolve `ok: true` com HTML renderizado, `final_url`, `http_status`, `title`, `elapsed_ms` e `profile_id`.
2. O objeto `ixbrowser` atual da OmniLink é aceito sem alteração de formato.
3. `ixbrowser.host` fora do loopback é rejeitado com `host_not_allowed`.
4. Uma página de captcha produz `error.code = "captcha"` (HTTP 422), **sem HTML**, **com** captura de tela.
5. Chamadas simultâneas ao mesmo perfil são serializadas; excedido `queue_wait_ms`, retorna `profile_busy`.
6. O perfil permanece aberto após a chamada e é fechado após `idle_close_minutes` sem uso.
7. Com o ixBrowser fechado, `GET /v1/health` retorna `degraded` e `/v1/render` retorna `ixbrowser_unavailable` (503).
8. Chamadas sem `x-api-key` válida retornam 401; sem service token, o Cloudflare Access barra antes de chegar à Bridge.
9. Bridge e `cloudflared` sobem sozinhos com o Windows e reiniciam após falha.
10. Os logs rotacionam e não contêm segredos nem HTML.

## 14. Roadmap pós-v1

1. **Página de lista:** espera/scroll configuráveis na mesma operação (listagens com carregamento tardio), sem endpoint novo.
2. **Paginação:** na primeira fase, a OmniLink pede cada página por URL, em chamadas independentes (Bridge continua sem estado).
3. **Ações opcionais** (campo `actions`, hoje reservado): rolar, clicar, esperar seletor.
4. **Sessão de navegação** (só se for necessário clicar em "próxima" dentro da mesma sessão): conceito de sessão aberta, fora do escopo atual.
5. **Outros marketplaces:** a Bridge já é genérica; basta a OmniLink enviar as URLs.

## 15. Pontos em aberto / a validar

1. Comportamento da Local API ao abrir um perfil que **já está aberto** (reaproveitar o endereço de debug?).
2. Formato exato do retorno da abertura de perfil e do campo de depuração (`debugging_address`) para a conexão CDP com o Playwright.
3. **Plano do ixBrowser** necessário para usar a Local API e os limites diários de criação/abertura de perfis (as fontes consultadas divergem; conferir na página oficial).
4. Lista inicial de **padrões de captcha/bloqueio** a partir de capturas reais do Mercado Livre.
5. Como garantir o **ixBrowser aberto e com a Local API ativa** após reinício do Windows.
6. Forma de integração do `/product/ixbrowser` existente com a Bridge (novo modo, nova rota ou substituição).
7. Valores finais dos parâmetros da seção 9.4 após testes de latência e consumo de memória.
8. Avaliar, depois da v1, extrair dados estruturados embutidos nas páginas (por exemplo JSON-LD) como alternativa aos seletores CSS, que tendem a quebrar quando o front muda.
