# All Tools MCP Server

Servidor MCP unico para o `llama-ui`, juntando:

- data/hora atual: `get_current_datetime`, `current_date`, `current_time`
- busca web: `news_search`, `web_search`, `fetch_url`
- Forge: `forge_txt2img`, `image_to_image`, `inpaint_image` e utilitarios `forge_*`

## Iniciar

Windows:

```powershell
.\start-all-tools-mcp.bat
```

Linux/macOS:

```sh
chmod +x ./start-all-tools-mcp.sh
./start-all-tools-mcp.sh
```

Por padrao ele sobe em `0.0.0.0:8767`. Voce pode trocar sem editar arquivo:

```sh
ALL_TOOLS_MCP_HOST=127.0.0.1 ALL_TOOLS_MCP_PORT=8767 ./start-all-tools-mcp.sh
```

O MCP do Forge le `../forge-mcp-server/.env`, entao troque a URL do Forge la quando necessario.

## Cadastrar no llama-ui

Use somente este servidor MCP para reduzir confusao de tool selection:

```text
http://100.94.118.37:8767/sse
```

Depois remova/desative os servidores antigos:

```text
http://127.0.0.1:8765/sse
http://127.0.0.1:8766/sse
```

## Prompt de sistema sugerido

```text
Para perguntas somente sobre data/hora local, use current_date ou current_time.
Para qualquer pergunta sobre fatos do presente ou periodo recente, incluindo hoje, ontem, recentemente, atualizado, atual, domingo, essa semana, ultimo, latest, current ou updated, use news_search ou web_search antes de responder.
Para noticias, use news_search. Para outras informacoes recentes da internet, use web_search.
Para resumir noticias ou fatos recentes, abra as fontes relevantes com fetch_url antes de responder.
Nunca invente manchetes, fontes, datas, eventos ou noticias simuladas. Se as ferramentas nao trouxerem fonte suficiente, diga que nao encontrou fonte confiavel.
Para criar imagem de produto, marca, pessoa, lugar ou coisa real/atual, primeiro use web_search/news_search e fetch_url para obter contexto. Se a aparencia precisa ser fiel, peca uma imagem de referencia ou use image_to_image/inpaint_image; nao use forge_txt2img puro para copiar produto real.
Para criar imagem livre/ficticia, use forge_txt2img.
Para editar imagem com mascara, use inpaint_image.
Nao use ferramentas de imagem para responder perguntas de data, hora ou busca web.
```
