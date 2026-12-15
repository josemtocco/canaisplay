# CanaisPlay → M3U para SS IPTV

## Situação da entrega

Projeto de automação pronto para subir no GitHub, com testes das regras de histórico e testes limitados na fonte. **Não é uma lista de canais com reprodução confirmada.** A primeira amostra não produziu links com vídeo decodificado; a lista inicial contém somente o cabeçalho. Não foram usados URLs de páginas HTML como se fossem streams.

A fonte tem um sitemap com milhares de páginas de jogos antigos, não milhares de canais de televisão. O sitemap aponta para o domínio anterior `canaisplay.shop`; o coletor normaliza apenas esse domínio para `canaisplayfm.shop`. Também percorre os links de campeonatos e times, as páginas `?paged=N`, a API pública usada pela página inicial e botões de carregar mais quando existirem.

A varredura integral e a reprodução no seu SS IPTV **ainda não foram comprovadas**. Veja `RELATORIO_ENTREGA.md`. Use apenas transmissões que você tem autorização para acessar. O projeto não contorna login, CAPTCHA, bloqueios geográficos ou DRM.

## Arquivos

- `gerar_m3u.py`: coletor e verificação de vídeo pelo FFmpeg.
- `.github/workflows/atualizar.yml`: execução automática e manual.
- `data/lista.m3u`: lista UTF-8, inicialmente vazia.
- `data/estado.json`: histórico persistente, salvo por commit, não por cache temporário.
- `data/catalogo.json`: catálogo da última execução (na entrega, apenas amostra).
- `data/inventario_sitemap.json`: inventário de URLs da fonte; não comprova reprodução.
- `data/relatorio.json` e `data/teste_adicional.json`: resultados limitados dos testes reais.
- `tests/`: testes automatizados das regras.

## Implantar no GitHub

1. Crie um repositório **público**, por exemplo `canaisplay-m3u`.
2. Extraia o ZIP e envie o conteúdo da pasta do projeto para a **raiz** do repositório, preservando `.github/workflows/atualizar.yml`. Não envie o ZIP como único arquivo. Se o envio pelo navegador ocultar `.github`, crie o arquivo pelo menu **Add file → Create new file**, com o caminho completo acima.
3. Em **Settings → Actions → General → Workflow permissions**, marque **Read and write permissions** e salve. Políticas da organização podem impedir essa opção.
4. Vá a **Actions → Atualizar playlist → Run workflow** e inicie a primeira execução. A primeira coleta integral pode ser demorada por conter milhares de eventos históricos.
5. Após o workflow terminar, confira `data/relatorio.json`: `complete`, `active`, `unknown`, `drm` e `errors`. Um workflow verde não significa que todos os canais funcionam.
6. Abra `data/lista.m3u` e clique em **Raw**. Copie a URL e use-a como lista externa no SS IPTV. Ela seguirá o padrão `https://raw.githubusercontent.com/SEU_USUARIO/SEU_REPOSITORIO/SEU_BRANCH/data/lista.m3u`. Substitua o branch pelo padrão real do repositório.

Não precisa habilitar GitHub Pages nem configurar IP residencial em secrets. Repositório privado normalmente não fornece uma URL Raw pública estável para a TV.

## Horários

O agendamento é `17 */6 * * *`: 00:17, 06:17, 12:17 e 18:17 **UTC** (21:17 do dia anterior, 03:17, 09:17 e 15:17 em Brasília, UTC−3). GitHub Actions pode atrasar execuções e desabilitar agendamentos em repositórios públicos sem atividade por 60 dias. O prazo máximo do job é 350 minutos; se excedido, a execução falha sem substituir a lista anterior, pois a publicação acontece só ao final. Não há garantia de concluir a varredura desta fonte em menos de seis horas.

## Regras de manutenção

- Novo item só entra na M3U após oito frames de vídeo serem decodificados pelo FFmpeg sem depender de cookies exportados do navegador.
- Sucesso zera o contador e atualiza o link, nome e categorias.
- HTTP 404/410 ou página explicitamente inexistente conta como falha definitiva, apenas em coleta completa.
- O canal só é removido na **sexta falha definitiva consecutiva**. Uma rodada bem-sucedida interrompe a sequência.
- Ausência só conta quando o catálogo está completo; canais antigos também são revisitados.
- Falhas de rede, 401/403/406/429/451, timeout e resultados inconclusivos **não** contam como inatividade: podem ser bloqueio da origem ou restrições do ambiente. Preservam o link anterior.
- Falha em qualquer página do catálogo torna a coleta incompleta e congela todos os incrementos de falhas. Se nenhum canal tocar e já houver estado, aplica-se a proteção contra apagão.
- Se um endereço passar a ser identificado como DRM, fica suprimido da M3U sem tentativa de descriptografia. O registro permanece no histórico para poder se recuperar com uma fonte não protegida.
- Um canal com várias categorias aparece em cada categoria original. Não se inventa uma categoria combinada. Quando a fonte não expõe categoria, usa-se `Sem categoria na fonte`, explicitamente como ausência de metadado.

Essa política conservadora pode manter canais inconclusivos por mais de seis execuções: seis execuções não equivalem a seis falhas definitivas.

## Compatibilidade SS IPTV

Usa `#EXTM3U`, UTF-8, `#EXTINF`, `tvg-name`, `tvg-logo`, `group-title` e `#EXTGRP`. Os endereços são diretos, nunca páginas de player. As opções de User-Agent e Referer são incluídas como ajuda para VLC e players que as suportem, **mas nem toda TV/versão do SS IPTV respeita essas opções**. Não há proxy nem serviço intermediário.

A validação no servidor é necessária, porém não garante reprodução no IP da TV, suporte a codecs, DASH ou estabilidade prolongada. Links temporários podem expirar antes da atualização seguinte. Não é possível garantir reprodução por seis horas apenas com uma lista estática.

## Executar localmente

Python 3.12, FFmpeg no PATH e Chromium do Playwright são necessários. Em um terminal aberto na pasta do projeto:

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m unittest discover -s tests -v
python gerar_m3u.py
```

No Linux, pode ser necessário `python -m playwright install --with-deps chromium`. No Windows, instale FFmpeg portátil e disponibilize-o apenas na janela de terminal ou no PATH do usuário; o projeto não altera configurações globais.

Para uma amostra, sem contar ausências ou incrementar falhas:

```sh
python gerar_m3u.py --page-limit 3 --item-limit 6
```

Por padrão não há limite artificial de páginas ou itens. O navegador é usado para botões dinâmicos e players; não há engenharia reversa para remover proteção de conteúdo. Edições simultâneas no repositório podem fazer o push falhar; não se usa `force push`, nem rebase automático que possa misturar históricos. Nesse caso, execute novamente a ação a partir do estado remoto.
