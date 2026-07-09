# Web Search MCP Server

Servidor MCP local para dar busca web ao modelo usado no `llama-ui`.

## Iniciar

Windows:

```powershell
.\start-web-search-mcp.bat
```

Linux/macOS:

```sh
chmod +x ./start-web-search-mcp.sh
./start-web-search-mcp.sh
```

Deixe a janela aberta.

## Cadastrar no llama-ui

Em `MCP Servers -> Add New Server`, use:

```text
http://127.0.0.1:8766/sse
```

Nao precisa preencher `Custom Headers`.

## Ferramentas

- `get_current_datetime`: retorna data, hora, dia da semana e timezone local.
- `current_date`: alias para perguntas sobre a data atual.
- `current_time`: alias para perguntas sobre a hora atual.
- `news_search`: busca noticias recentes e instrui o modelo a nao inventar manchetes.
- `web_search`: busca na web usando DuckDuckGo HTML.
- `fetch_url`: abre uma pagina especifica e extrai texto legivel.

## Prompt sugerido

```text
Quando eu perguntar somente que dia e hoje, a data local, agora ou que horas sao, use get_current_datetime, current_date ou current_time.
Quando a pergunta envolver fatos do presente ou periodo recente, incluindo palavras como hoje, ontem, recentemente, atualizado, atual, domingo, essa semana, ultimo, latest, current ou updated, use news_search ou web_search antes de responder. Abra os resultados mais relevantes com fetch_url quando precisar confirmar detalhes.
Para noticias, use news_search. Para lancamentos, versoes, precos, pessoas, eventos ou informacoes recentes da internet, use web_search antes de responder.
Nunca invente manchetes, fontes, datas, eventos ou noticias simuladas. Se as ferramentas nao trouxerem fonte suficiente, diga que nao encontrou fonte confiavel.
```

Exemplo:

```text
Use web_search para pesquisar quais foram as novidades mais recentes do llama.cpp em julho de 2026 e resuma com fontes.
```

## Observacoes

Este MCP nao usa chave de API. Ele depende do acesso da sua maquina a internet e pode falhar se o mecanismo de busca bloquear requisicoes automatizadas. Para uso pesado, o ideal e trocar a implementacao por uma API de busca como Brave Search, Tavily, SerpAPI ou Google Custom Search.
