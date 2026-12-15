# Relatório de entrega — 15/12/2026

## Resultado real

- Sitemap lido: 14.055 URLs brutas. Muitas são eventos antigos; há URLs externas, domínio anterior e duplicações. Não são 14.055 canais.
- Primeira amostra: 3 páginas de listagem; 6 páginas de transmissão examinadas.
- Segunda amostra: 6 páginas adicionais de transmissão.
- Total de páginas de transmissão examinadas: 12.
- Vídeo confirmado por decodificação: 0.
- Inconclusivos: 8.
- Páginas inexistentes: 2.
- Protegidos por DRM: 2 (SporTV e Multishow).
- Coleta integral concluída: **não**.
- Teste no SS IPTV/TV do usuário: **não realizado**.

**A lista inicial está vazia, com cabeçalho M3U, por não haver links com reprodução comprovada.** Não seria correto incluir páginas HTML, manifestações protegidas ou streams que falharam na decodificação e apresentar a lista como funcional.

## Problemas observados

Players externos forneceram links temporários HLS, mas o FFmpeg não comprovou vídeo no ambiente de teste. Alguns retornaram `Invalid data found when processing input`. Isso não prova inatividade definitiva nem permite concluir que funcionarão no SS IPTV. Outros players forneceram DASH com `ContentProtection`; esses foram excluídos sem descriptografia. Não houve contorno de DRM, CAPTCHA ou bloqueio de acesso.

## Verificação da automação

13 testes automatizados aprovados: adição, seis falhas, reset por sucesso, preservação em resultados inconclusivos, bloqueio de incrementos em coleta parcial, ausência em catálogo completo, preservação de URL, supressão e recuperação de DRM, UTF-8/categorias, próxima página, carregar mais e normalização do sitemap. São testes das regras, não testes ponta a ponta de todos os canais.

O coletor não impõe limites no modo normal; a execução de teste usou limites explícitos e registrou `complete=false`. O agendamento no GitHub foi preparado, mas a implantação e o tempo de uma varredura integral no GitHub **não foram testados**.

## Critérios para considerar implantação concluída

1. Primeira coleta integral terminar dentro do limite do GitHub Actions.
2. Conferir `complete=true` e tratar erros de catálogo sem apagar o estado anterior.
3. Haver canais com `active > 0` e uma lista não vazia.
4. Testar a URL Raw no SS IPTV da TV, inclusive expiração de links e dependência de Referer.

A entrega satisfaz a estrutura do projeto e as regras automatizadas verificadas. **Não satisfaz ainda o objetivo de fornecer uma playlist reproduzível com todos os canais da fonte.**
