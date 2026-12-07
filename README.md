# 🏪 ERP Varejo & Plataforma Inteligente

> **ERP para Varejo integrado a Analytics, Machine Learning e Inteligência Artificial**

Uma plataforma conceitual para gestão de operações de varejo, integrando **vendas, estoque, compras, financeiro, clientes, fiscal, logística, Business Intelligence, Machine Learning e GenAI** em um ecossistema único.

---

## 📌 Visão Geral

Um ERP (Enterprise Resource Planning) para varejo centraliza os principais processos operacionais de uma empresa, permitindo que diferentes áreas compartilhem informações em tempo real.

A plataforma proposta evolui o conceito tradicional de ERP ao incorporar recursos de:

- 📊 Data Analytics
- 📈 Business Intelligence
- 🤖 Machine Learning
- 🧠 Generative AI
- 🔮 Predictive Analytics
- ⚙️ MLOps
- 🌐 Omnichannel
- 🔗 Integração via APIs

O objetivo é transformar os dados operacionais gerados pelo ERP em **informações, previsões e recomendações para tomada de decisão**.

---

# 🎯 Objetivos

- Centralizar a operação do varejo.
- Integrar vendas, estoque, compras e financeiro.
- Automatizar processos operacionais.
- Disponibilizar indicadores de desempenho.
- Permitir análise histórica e preditiva.
- Apoiar decisões estratégicas.
- Reduzir rupturas e excesso de estoque.
- Melhorar a previsão de demanda.
- Identificar anomalias.
- Criar recomendações baseadas em dados.

---

# 🧩 Módulos do ERP

## 🛒 1. PDV — Ponto de Venda

Responsável pelo processo de venda ao consumidor.

O operador pode acessar diretamente `http://localhost:8000/pdv/`. Essa rota apresenta somente a experiência do PDV, com uma dock dedicada e seleção da loja. As ações **Abrir caixa**, **Fechar caixa** e **Novo PDV** ficam na dock e abrem formulários modais; abertura e fechamento permitem escolher o terminal, cujo nome e estado permanecem visíveis no cartão de caixa acima da área de venda. Cada ação aparece conforme as sessões existentes e as permissões do usuário. A rota reutiliza a aplicação e as APIs do ERP e exige permissão de operação ou gestão de caixa.

### Funcionalidades

- Registro de vendas.
- Leitura de código de barras.
- Consulta de produtos.
- Aplicação de descontos.
- Formas de pagamento.
- Pagamento dividido.
- Cancelamento de itens.
- Cancelamento de vendas.
- Trocas e devoluções.
- Identificação do cliente.
- Emissão de documentos fiscais.
- Fechamento de caixa.

### Fluxo

```text
Cliente
   ↓
PDV
   ↓
Venda
   ├──→ Estoque
   ├──→ Financeiro
   ├──→ Fiscal
   └──→ Analytics
```

---

# 📦 2. Gestão de Estoque

Controla a quantidade e movimentação dos produtos.

### Funcionalidades

- Estoque atual.
- Estoque disponível.
- Estoque reservado.
- Estoque mínimo.
- Estoque máximo.
- Entrada de mercadorias.
- Saída de mercadorias.
- Transferência entre lojas.
- Inventário.
- Ajustes.
- Perdas.
- Avarias.
- Devoluções.
- Produtos em trânsito.

### Indicadores

- Giro de estoque.
- Cobertura de estoque.
- Taxa de ruptura.
- Estoque parado.
- Valor do estoque.
- Curva ABC.

---

# 🏷️ 3. Cadastro de Produtos

Centraliza as informações dos produtos comercializados.

### Informações

```text
Produto
├── SKU
├── Código de barras
├── Nome
├── Descrição
├── Categoria
├── Subcategoria
├── Marca
├── Unidade
├── Custo
├── Preço de venda
├── Margem
├── Estoque mínimo
├── Estoque máximo
├── Fornecedor
└── Tributação
```

Para segmentos como moda, um produto pode possuir diversas variantes:

```text
Produto
   │
   ├── Cor
   ├── Tamanho
   └── Modelo
        ↓
       SKU
```

### Implementação atual

O cadastro operacional inclui nome, descrição, SKU, código de barras, unidade, custo, preço de venda, categoria/subcategoria, marca, fornecedores, estoque mínimo/máximo e situação ativa. SKU e código de barras (quando informados) são normalizados para maiúsculas e únicos dentro do Workspace. A margem em valor e percentual sobre o preço de venda é calculada na resposta; não é armazenada como dado independente. Um grupo de variantes associa registros vendáveis separados: cada combinação mantém seu próprio SKU, código, preço e saldo de estoque.

Categoria, subcategoria e marca são cadastros do Workspace; podem ser mantidos no Admin, e a tela operacional os disponibiliza como opções. O vínculo a fornecedores aceita vários registros, incluindo SKU e custo específicos do fornecedor no Admin. Os dados tributários continuam no módulo Fiscal, vinculados por produto/emitente/operação. Preço, custo e níveis mínimo/máximo permanecem comuns às filiais do Workspace; uma política diferente por loja ainda não está implementada. A tela operacional permite pesquisar, cadastrar, editar e inativar produtos conforme as permissões do usuário; a exclusão é bloqueada para preservar o histórico de vendas e estoque.

A API de catálogo oferece `GET /api/v1/products/?search=<termo>`, `POST /api/v1/products/` e `PATCH /api/v1/products/{id}/`; categorias e marcas são consultadas em `/api/v1/product-categories/` e `/api/v1/product-brands/`. Fornecedores são associados pelo campo `supplier_ids`.

### Fornecedores — implementação atual

Em **Operação → Fornecedores**, usuários autorizados podem cadastrar, pesquisar, editar e inativar fornecedores. O cadastro é compartilhado pelo workspace e contém nome, documento, e-mail e telefone. Documentos numéricos são normalizados para dígitos e documentos alfanuméricos para maiúsculas; documentos não vazios são únicos dentro do workspace. A API é `GET/POST /api/v1/suppliers/` e `GET/PATCH /api/v1/suppliers/{id}/`. O grupo `DEMO_QA` recebe permissões de cadastro e edição ao executar `manage.py sync_demo_supplier_permissions` em bancos já existentes; o comando é aditivo e preserva as demais permissões. Endereço, contatos adicionais, condições comerciais e dados bancários ainda não fazem parte do perfil nesta fase.

---

# 🛒 4. Gestão de Compras

Responsável pelo processo de aquisição de produtos.

### Fluxo

```text
Necessidade
     ↓
Sugestão de compra
     ↓
Cotação
     ↓
Fornecedor
     ↓
Pedido de compra
     ↓
Recebimento
     ↓
Conferência
     ↓
Entrada no estoque
```

### Funcionalidades

- Solicitação de compra.
- Cotação.
- Comparação de fornecedores.
- Pedido de compra.
- Aprovação.
- Recebimento.
- Conferência.
- Devolução ao fornecedor.
- Histórico de compras.

### Implementação operacional atual

Em **Operação → Compras**, usuários com as permissões apropriadas podem criar pedidos para a loja ativa, informando fornecedor, vencimento e um ou mais produtos com quantidade e custo unitário. O ERP calcula o total e permite consultar pedidos por referência ou fornecedor. O recebimento pode ser integral ou parcial: cada entrada informa as quantidades efetivamente conferidas, atualiza o estoque e cria uma conta a pagar apenas pelo valor recebido. O pedido permanece parcialmente recebido enquanto houver saldo pendente. Cada entrada possui referência, operador, itens, classificação contábil, centro de custo e chave de idempotência. A conta de ativo de estoque e o centro de custo padrão são parametrizados por workspace e podem ser ajustados em cada recebimento. A API está disponível em `GET/POST /api/v1/purchases/`, `GET /api/v1/purchases/{id}/`, `POST /api/v1/purchases/{id}/receive/` e `GET/PATCH /api/v1/purchases/receiving-settings/`.

Cotações, comparação de propostas, aprovações, edição/cancelamento de pedidos, conferência formal de divergências e devolução ao fornecedor ainda não estão implementados. A parametrização contábil do recebimento classifica o ativo em estoque; a baixa para CMV continua ocorrendo pela regra gerencial das vendas.

---

# 💰 5. Financeiro

Integra as operações comerciais aos processos financeiros.

## Contas a receber

Contas a receber possuem página própria em **Financeiro → Contas a receber**. É possível cadastrar um recebível avulso sem vínculo com venda; cliente, conta de receita, referência, valor positivo e vencimento são obrigatórios, e centro de custo é opcional. A conta de vendas e o centro padrão da loja aparecem pré-selecionados quando configurados. A listagem pode ser filtrada por cliente, vencimento, data efetiva do pagamento e situação. A liquidação registra data, forma e referência em um formulário; conta e centro também são levados para o movimento financeiro gerado.

## Contas a pagar

Contas a pagar possuem página própria em **Financeiro → Contas a pagar**. O cadastro avulso não exige pedido de compra, mas exige fornecedor ativo, loja, conta de despesa, referência, valor positivo e vencimento; centro de custo é opcional e recebe o padrão da loja quando configurado. A lista pode ser filtrada por fornecedor, vencimento, data efetiva do pagamento e situação. A liquidação registra data, forma e referência, e a classificação contábil da conta e do centro de custo é carregada ao movimento financeiro.

```text
Venda
 ↓
Pagamento
 ↓
Conta a receber
 ↓
Recebimento
 ↓
Conciliação
```

## Contas a pagar

```text
Compra
 ↓
Fornecedor
 ↓
Conta a pagar
 ↓
Pagamento
```

### Funcionalidades

- Contas a pagar.
- Contas a receber.
- Fluxo de caixa.
- Controle de caixa.
- Despesas.
- Receitas.
- Centros de custo.
- Conciliação bancária.
- DRE.
- Fechamento financeiro.

Na implementação atual, o fluxo consolidado recebe pagamentos confirmados de vendas, liquidações de recebíveis/contas a pagar, reembolsos confirmados, fundo inicial, diferenças de caixa e despesas manuais categorizadas. A loja pode manter vários PDVs, cada um com sua sessão e conferência de dinheiro. Plano de contas, centros de custo e DRE gerencial por competência ou caixa estão disponíveis; importação/conciliação bancária e fechamento contábil por período continuam pendentes.

---

# 🧾 6. Fiscal

Responsável pelo tratamento das operações fiscais.

### Possíveis recursos

- NF-e.
- NFC-e.
- NFS-e.
- Tributação.
- ICMS.
- PIS.
- COFINS.
- Regras fiscais.
- Cancelamento.
- Devolução.
- Escrituração.

> A implementação fiscal deve considerar as regras e obrigações aplicáveis ao contexto brasileiro e ser validada com profissionais especializados.

### Direção da implementação

O escopo definido para a primeira integração é **NFC-e modelo 65, emissão direta para SEFAZ-SC, com certificado A1**. A camada fiscal ficará isolada por módulo e por adapter estadual. O ERP ainda não transmite documentos: o cadastro atual não contém os dados fiscais do emitente e dos itens, e não há certificado, CSC, credenciamento ou parâmetros de homologação configurados.

Em Santa Catarina, o credenciamento do PAF-NFC-e é concedido à empresa desenvolvedora e há especificação estadual própria; portanto, a emissão direta só pode avançar depois de verificar e cumprir esse credenciamento e requisitos aplicáveis ao software. A SEF-SC descreve o processo e o [Ato DIAT 54/2026](https://legislacao.sef.sc.gov.br/html/atos_diat/2026/atodiat_26_054.htm) estabelece regras para as desenvolvedoras de PAF-NFC-e. O contribuinte também deve gerar CSC para homologação e produção usando certificado digital no sistema da SEF-SC ([orientação oficial sobre NFC-e](https://www.sef.sc.gov.br/saiba-mais/nfc-e-nota-fiscal-de-consumidor-eletronica)).

Antes da emissão em homologação, faltam: CNPJ/IE/CRT e endereço do emitente; série e numeração; CSC de homologação; classificação fiscal e tributação por produto (NCM, CFOP, CSOSN/CST, origem e unidade); credenciamento/autorizações exigidas pela SEF-SC; e validação do fluxo com a contabilidade. Certificado A1 e CSC serão segredos de ambiente/secret manager, nunca versionados no repositório. Não use produção até concluir a homologação e a validação fiscal.

---

# 👥 7. CRM e Clientes

Centraliza o relacionamento com o consumidor.

### Informações

```text
Cliente
   ↓
Histórico de compras
   ↓
Produtos comprados
   ↓
Frequência
   ↓
Ticket médio
   ↓
Comportamento
```

### Funcionalidades

- Cadastro de clientes.
- Histórico de compras.
- Segmentação.
- Fidelidade.
- Pontos.
- Cashback.
- Cupons.
- Campanhas.
- Preferências.
- Histórico de relacionamento.

### Fronteira de dados e estado atual

`Workspace` representa a empresa ou rede varejista; cada `Store` é uma loja/filial vinculada a um workspace. Clientes, produtos e fornecedores pertencem ao workspace e são compartilhados pelas filiais da empresa. Estoque e vendas continuam vinculados à loja. O acesso do usuário é concedido por loja; ao selecionar uma loja autorizada, ele consulta e associa cadastros do workspace correspondente. Documentos de cliente são normalizados e únicos dentro do workspace quando informados; SKU de produto também é único dentro do workspace. Workspaces distintos mantêm esses cadastros separados. Assim, o cliente pode comprar em qualquer filial da mesma empresa sem duplicar o cadastro, mas não é compartilhado entre empresas/workspaces.

O cadastro de cliente aceita nome e dados de contato/documento opcionais, data de nascimento opcional e endereços múltiplos (residencial, trabalho, entrega, cobrança ou outro). CEP e UF são validados/normalizados; apenas um endereço pode ser marcado como padrão por cliente. Documentos informados são normalizados e deduplicados por workspace. Na operação, a seção **Clientes** permite busca por nome, documento, e-mail ou telefone e abre um perfil com edição, endereços, consentimentos, solicitações de privacidade e histórico consolidado de vendas nas lojas que o usuário pode acessar. Para proteger o acesso, histórico e exportação exigem permissão de leitura de vendas. O cadastro não obriga coletar data de nascimento ou documento quando não forem necessários.

### Consentimento, privacidade e dados pessoais

Preferências de comunicação de marketing são registradas separadamente por finalidade e canal (e-mail, SMS, WhatsApp ou telefone), com decisão, versão da política e referência de evidência. O estado inicial é sem consentimento; a interface não presume adesão e não dispara campanhas. Os eventos de consentimento são append-only: correções são registradas como novo evento de concessão/revogação, preservando o histórico. O consentimento para marketing não deve ser confundido com a base legal para processar uma venda ou cumprir obrigações fiscais; o controlador deve definir e documentar as bases legais e prazos de retenção aplicáveis.

Solicitações de acesso, correção, anonimização, portabilidade e informação sobre compartilhamento ficam registradas com status. A anonimização exige solicitação aprovada por usuário autorizado; remove identificadores diretos e endereços do cadastro, mantendo registros transacionais necessários e o histórico da solicitação. A aplicação não define automaticamente prazo de retenção nem substitui a avaliação do controlador e de sua assessoria jurídica. Esse fluxo segue como referência os direitos dos titulares e as condições para consentimento e revogação descritos na [LGPD](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm), na [orientação da ANPD sobre direitos dos titulares](https://www.gov.br/anpd/pt-br/assuntos/titular-de-dados-1/direito-dos-titulares) e no [guia da ANPD sobre agentes de tratamento e encarregado](https://www.gov.br/anpd/pt-br/centrais-de-conteudo/materiais-educativos-e-publicacoes/guia_lgpd_final.pdf).

Endpoints autenticados da API de clientes:

```text
/api/v1/customers/?search=<termo>
/api/v1/customers/segments/?days=90&min_frequency=4
/api/v1/customers/{id}/history/
/api/v1/customers/{id}/loyalty/
/api/v1/customers/{id}/export/
/api/v1/customers/{id}/addresses/
/api/v1/customers/{id}/consents/
/api/v1/customers/{id}/privacy-requests/
/api/v1/customers/{id}/anonymize/
```

### Segmentação e fidelidade (primeira etapa)

A API `GET /api/v1/customers/segments/?days=90&min_frequency=4` calcula os grupos a partir de vendas concluídas nas lojas autorizadas: `NO_PURCHASE` (nenhuma), `RECENT` (compra dentro do período e abaixo da frequência), `FREQUENT` (frequência mínima no período) e `AT_RISK` (já comprou, mas não no período). Cancelamentos não entram; devoluções são abatidas do gasto líquido informado. Os parâmetros são limitados a 7–365 dias e frequência de 2–100. São critérios analíticos informativos, configuráveis na tela de Clientes, sem disparo de comunicação.

O programa de pontos é configurado por workspace no Admin (`LoyaltyProgram`) e vem desativado. A empresa define o multiplicador de pontos por unidade monetária e o valor mínimo de venda antes de ativar; a regra ganha uma versão a cada alteração. Em bancos já existentes, execute `manage.py sync_loyalty_permissions` após as migrações para liberar as telas de configuração/consulta ao grupo `RETAIL_ADMIN` sem remover permissões personalizadas. O crédito é idempotente e só é lançado quando a venda está concluída e todos os pagamentos estão recebidos; vendas a prazo acumulam após a liquidação do recebível. Devoluções anteriores ao crédito reduzem a base de cálculo; devoluções parciais posteriores estornam pontos proporcionalmente, e cancelamentos estornam o saldo restante. Os pontos são arredondados para baixo. `LoyaltyEntry` é append-only e registra venda/devolução de origem, referência, versão e retrato da regra (valor-base elegível, multiplicador e mínimo), operador e data. A tela Clientes permite consultar saldo e ledger somente nas lojas autorizadas ao perfil. Nesta etapa ainda não há resgate de pontos nem ajustes manuais, pois precisam de regras comerciais próprias.

Campanhas, cupons, cashback e previsões de churn permanecem fora desta etapa, até haver regras comerciais aprovadas e dados operacionais confiáveis.

---

# 🏬 8. Gestão de Multi-Lojas

`Workspace` representa a empresa/rede e `Store` representa cada filial. A plataforma compartilha catálogo, clientes e fornecedores dentro do workspace; vendas, compras, saldo e movimentações de estoque são vinculados à filial. Cada filial possui código único dentro da empresa, situação ativa, contato, endereço e fuso horário. O cadastro fiscal do emitente permanece separado no módulo Fiscal.

O acesso é concedido em dois níveis: **Acessos por workspace** autoriza administrar a empresa e cadastrar sua primeira filial; **Acessos por loja** determina em quais filiais o usuário opera. O usuário que cria uma loja recebe acesso a ela automaticamente. Para criar filiais, o usuário precisa ter acesso ao workspace; a permissão RBAC sozinha não concede acesso a outra empresa. O grupo `RETAIL_ADMIN` pode administrar acessos por workspace. Atribuições são mantidas no Django Admin.

O estoque é independente por filial. Transferências entre lojas do mesmo workspace seguem `DRAFT → IN_TRANSIT → RECEIVED`; diferenças de recebimento são encerradas no estado `DIVERGENT`, com a quantidade efetiva e justificativa por item. O envio debita a origem; o recebimento credita apenas o contado, ambos com movimentação e operador dentro de transações. A diferença fica auditada na transferência, mas não é contabilizada em depósito de trânsito separado. Inventários são iniciados como rascunho com saldo esperado e quantidade física informada; a conclusão compara as diferenças, valida as reservas ativas e aplica ajustes com movimentações auditáveis. Se houve movimento de estoque depois do início da contagem, a conclusão é bloqueada para evitar sobrescrever vendas ou recebimentos; cancele e refaça a contagem.

API de lojas e transferências:

- `GET/POST /api/v1/stores/`; `GET/PATCH/DELETE /api/v1/stores/{id}/` (a exclusão permanece sujeita à proteção do histórico e das chaves relacionadas).
- `GET/POST /api/v1/inventory/transfers/`; `GET /api/v1/inventory/transfers/{id}/`.
- `POST /api/v1/inventory/transfers/{id}/dispatch/`, `/receive/` e `/cancel/`.
- `GET/POST /api/v1/inventory/counts/`; `POST /api/v1/inventory/counts/{id}/complete/` e `/cancel/`.
- O recebimento pode enviar `items` com `item_id`, `received_quantity` e `discrepancy_reason`; informe todos os itens, e justifique quantidades menores que as enviadas. Omitir `items` mantém a confirmação integral legada.
- O cabeçalho `X-ERP-Store-ID` seleciona a filial. Para criar uma transferência, o usuário deve acessar origem e destino; as duas lojas precisam estar ativas e pertencer ao mesmo workspace. O recebimento exige acesso à loja destino e o envio exige acesso à origem.
- O grupo `STORE_MANAGER`, `INVENTORY_OPERATOR` e `DEMO_QA` recebe permissões do fluxo. Após atualizar um banco existente, execute `manage.py sync_multistore_permissions`; o comando é aditivo e preserva permissões personalizadas.

Preços e níveis mínimo/máximo de estoque dos produtos continuam compartilhados no workspace. Preço por filial, promoções, metas, desempenho, cadastro de vendedores, turnos/caixas e depósito central ainda não estão implementados; dependem de regras comerciais e operacionais próprias.

---

# 🌐 9. Omnichannel

Integra diferentes canais de venda.

```text
       PDV     E-commerce    Marketplace
        │           │             │
        └───────────┼─────────────┘
                    ▼
              Pedidos por canal
                    │
                    ▼
             Loja de atendimento
                    │
           Saldo físico - reservas
```

### Canais

- Loja física.
- E-commerce.
- Marketplace.
- Aplicativo.
- Social commerce.

O objetivo é oferecer uma visão integrada da operação.

### Fundação implementada

O ERP recebe pedidos de canal sem registrá-los prematuramente como vendas concluídas. A API cria o pedido com canal (`ECOMMERCE`, `MARKETPLACE`, `APP`, `SOCIAL` ou `OTHER`), referência externa, loja de atendimento, cliente opcional e modalidade `PICKUP` ou `DELIVERY`. Preço é copiado do catálogo no recebimento; tentativas repetidas com a mesma referência e o mesmo conteúdo retornam o pedido existente, enquanto uma colisão com conteúdo diferente retorna HTTP 409. A referência externa é única por workspace e canal.

O fluxo operacional é `NEW → RESERVED → PREPARING → READY_FOR_PICKUP` (retirada) ou `OUT_FOR_DELIVERY` (entrega) → `COMPLETED`. Cancelamentos liberam reservas antes da expedição. A reserva é mantida por 30 minutos enquanto aguarda separação (configurável por `ORDER_RESERVATION_MINUTES`); quando a separação começa, ela deixa de expirar automaticamente e só é consumida na conclusão ou liberada no cancelamento. Estoque disponível considera reservas ativas; o PDV, ajustes e transferências não podem consumir as quantidades reservadas. A conclusão cria uma venda com canal e referência externa preservados.

O pagamento tem estado independente do pedido. `POST /api/v1/orders/{id}/record-payment/` registra a confirmação ou falha recebida pelo ERP; nesta etapa, o registro é uma confirmação interna, sem validação com gateway. Pedido pago não pode ser cancelado enquanto o fluxo de reembolso de pedidos de canal não estiver integrado. O histórico append-only de pedido registra mudanças de estado e pagamento, usuário e horário.

Endpoints principais: `GET/POST /api/v1/orders/`, `GET /api/v1/orders/{id}/`, e ações `reserve/`, `prepare/`, `fulfill/`, `record-payment/`, `complete/` e `cancel/`. Todos respeitam o acesso à loja e as permissões RBAC. Os saldos em `GET /api/v1/inventory/balances/` incluem `reserved_quantity` e `available_quantity`. Use `X-ERP-Store-ID` para selecionar a filial. A expiração pode ser executada periodicamente com `manage.py expire_sales_order_reservations` (por exemplo, a cada minuto no agendador do ambiente).

O QA Studio oferece presets para criar pedidos de retirada/entrega e percorrer as ações da API; o pagamento desses exemplos é simulado no ERP. Ainda não há conectores de entrada para e-commerce/marketplaces, inbox de webhooks, tarifas/frete, múltiplos pacotes, divisão de atendimento entre lojas, recebimento parcial, conciliação de pedidos nem reembolso por canal. A entrega usa endereço informado no pedido; esses dados pessoais seguem sujeitos à política de acesso e retenção da empresa.

---

# 📊 10. Business Intelligence

O ERP gera grande quantidade de dados operacionais.

Esses dados podem alimentar dashboards e indicadores.

## Vendas

- Faturamento.
- Ticket médio.
- Quantidade vendida.
- Margem.
- Crescimento.
- Venda por loja.
- Venda por produto.
- Venda por categoria.

## Estoque

- Giro.
- Cobertura.
- Ruptura.
- Estoque parado.
- Curva ABC.

## Clientes

- Frequência.
- Ticket médio.
- LTV.
- Retenção.
- Churn.
- Recência.

---

# 🤖 11. Machine Learning

O ERP pode evoluir de um sistema **descritivo** para um sistema **preditivo**.

## Previsão de demanda

```text
Histórico de vendas
        +
Sazonalidade
        +
Preço
        +
Promoções
        +
Feriados
        +
Características do produto
        ↓
   Machine Learning
        ↓
Previsão de demanda
```

Exemplo:

```text
Produto: Tênis X

Demanda prevista:
850 unidades

Período:
Próximos 30 dias
```

---

# 📦 12. Reposição Inteligente

A previsão de demanda pode alimentar automaticamente o processo de compras.

```text
Estoque atual
      +
Demanda prevista
      +
Lead Time
      +
Estoque de segurança
      ↓
Necessidade estimada
      ↓
Sugestão de compra
```

Exemplo:

```text
Produto X

Estoque atual:        40
Demanda prevista:    120
Estoque segurança:    20

Recomendação:
Comprar aproximadamente 100 unidades
```

---

# 💰 13. Pricing Inteligente

Machine Learning pode auxiliar na definição de preços.

```text
Preço
  ↓
Demanda
  ↓
Elasticidade
  ↓
Margem
  ↓
Concorrência
  ↓
Preço recomendado
```

Possíveis aplicações:

- previsão de demanda;
- elasticidade de preço;
- otimização de margem;
- identificação de produtos sensíveis a preço;
- simulação de promoções.

---

# 🚨 14. Detecção de Anomalias

Modelos podem identificar comportamentos fora do padrão.

Exemplo:

```text
Vendas esperadas
        │
        │      ●
        │     ●
        │    ●
        │ ● ●
        │
        └────────────────
                  ↑
               Anomalia
```

Possíveis aplicações:

- queda inesperada nas vendas;
- aumento de devoluções;
- movimentação incomum de estoque;
- comportamento anormal de lojas;
- divergências financeiras;
- alterações inesperadas no ticket médio.

---

# 🧠 15. Generative AI

Uma camada de GenAI pode funcionar como um **copiloto para gestores**.

Em vez de consultar dezenas de relatórios, o usuário poderia perguntar:

> "Quais produtos tiveram queda nas vendas esta semana?"

Ou:

> "Quais lojas estão apresentando risco de ruptura?"

Ou:

> "Por que as vendas da loja 03 caíram?"

A arquitetura poderia combinar:

```text
Usuário
   ↓
Interface Conversacional
   ↓
LLM
   ↓
Agente
   ├── ERP
   ├── Banco de dados
   ├── BI
   ├── Documentos
   └── Modelos ML
   ↓
Resposta contextualizada
```

---

# 🏗️ Arquitetura Conceitual

```text
                         ┌───────────────────────┐
                         │        USUÁRIOS       │
                         │ Gerente │ Operador    │
                         │ Compras │ Financeiro  │
                         └───────────┬───────────┘
                                     │
                                     ▼
                         ┌───────────────────────┐
                         │       FRONTEND        │
                         │ Web │ Mobile │ PDV    │
                         └───────────┬───────────┘
                                     │
                                     ▼
                  ┌─────────────────────────────────┐
                  │            ERP CORE             │
                  │                                 │
                  │ Produtos │ Vendas │ Estoque     │
                  │ Compras  │ Financeiro │ CRM     │
                  │ Fiscal   │ Logística │ Clientes │
                  └────────────────┬────────────────┘
                                   │
                    ┌──────────────┼──────────────┐
                    │              │              │
                    ▼              ▼              ▼
              ┌──────────┐   ┌──────────┐   ┌──────────┐
              │ ERP DB   │   │ Data Lake│   │   APIs   │
              └────┬─────┘   └────┬─────┘   └────┬─────┘
                   │              │              │
                   │              ▼              │
                   │       ┌──────────────┐      │
                   │       │ BI / Analytics│     │
                   │       └───────┬──────┘      │
                   │               │             │
                   │               ▼             │
                   │       ┌──────────────┐      │
                   └──────►│ ML / AI Layer│◄─────┘
                           └───────┬──────┘
                                   │
                                   ▼
                         ┌──────────────────┐
                         │ Decision Support │
                         │                  │
                         │ Previsão         │
                         │ Recomendação     │
                         │ Anomalias        │
                         │ GenAI Assistant  │
                         └──────────────────┘
```

---

# 🔄 Fluxo Integrado

Uma venda pode desencadear uma cadeia completa de processos:

```text
                    CLIENTE
                       │
                       ▼
                     VENDA
                       │
        ┌──────────────┼──────────────┐
        ▼              ▼              ▼
     ESTOQUE       FINANCEIRO       FISCAL
        │              │              │
        ▼              ▼              ▼
    Atualização     Recebimento    Documento
        │
        ▼
   DATA PLATFORM
        │
        ├───────────────┐
        ▼               ▼
      BI/BI           MACHINE
                       LEARNING
                         │
                         ▼
                    RECOMENDAÇÃO
                         │
                         ▼
                  DECISÃO GERENCIAL
```

---

# 📈 Camada de Dados

Uma arquitetura analítica pode separar o banco transacional do ambiente analítico.

```text
ERP
 │
 ▼
OLTP Database
 │
 ▼
ETL / ELT
 │
 ▼
Data Warehouse / Lakehouse
 │
 ├──► BI
 │
 ├──► Analytics
 │
 └──► Machine Learning
```

Essa separação evita que consultas analíticas pesadas prejudiquem a operação do ERP.

---

# ⚙️ MLOps

Os modelos de Machine Learning podem ser integrados a um ciclo de MLOps:

```text
Dados
 ↓
Data Validation
 ↓
Feature Engineering
 ↓
Training
 ↓
Evaluation
 ↓
Experiment Tracking
 ↓
Model Registry
 ↓
Deployment
 ↓
Prediction
 ↓
Monitoring
 ↓
Retraining
```

Possíveis componentes:

- MLflow.
- Feature Store.
- Model Registry.
- Data Validation.
- Model Monitoring.
- Drift Detection.
- CI/CD.

---

# 🖥️ Interface

Uma interface administrativa poderia ser construída com:

```text
Dashboard
│
├── Visão Geral
├── Vendas
├── Estoque
├── Produtos
├── Compras
├── Clientes
├── Financeiro
├── Lojas
├── Analytics
├── Machine Learning
└── AI Assistant
```

### Dashboard executivo

```text
┌──────────────────────────────────────────────┐
│             RETAIL INTELLIGENCE              │
├────────────┬────────────┬────────────────────┤
│ Faturamento│ Ticket     │ Margem             │
│ R$ 850 mil │ R$ 185     │ 32%                │
├────────────┴────────────┴────────────────────┤
│                                              │
│           Evolução das Vendas                │
│                                              │
├──────────────────────┬───────────────────────┤
│ Top Produtos         │ Alertas               │
│                      │                       │
│ Produto A            │ ⚠ Ruptura            │
│ Produto B            │ ⚠ Queda de vendas    │
│ Produto C            │ ✓ Estoque saudável   │
└──────────────────────┴───────────────────────┘
```

---

# 🧰 Stack Tecnológica — Proposta

Stack definida para esta proposta:

| Camada | Tecnologias possíveis |
|---|---|
| Frontend | React |
| Núcleo transacional do ERP | Python / Django + Django REST Framework (DRF) |
| Serviços especializados de ML e GenAI | Python / FastAPI |
| Database | PostgreSQL |
| Cache | Redis |
| Data | Pandas / Polars |
| Analytics | Python |
| BI | Power BI / Streamlit |
| ML | Scikit-learn / XGBoost / LightGBM |
| MLOps | MLflow |
| LLM | OpenAI / Gemini / modelos open-source |
| RAG | LangChain / LangGraph |
| Vector DB | pgvector |
| Containers | Docker |
| CI/CD | GitHub Actions |

---

# 🔐 Segurança

Uma plataforma empresarial deve considerar:

- autenticação;
- autorização;
- RBAC;
- controle por perfil;
- auditoria;
- logs;
- criptografia;
- proteção de dados;
- backup;
- recuperação de desastre;
- segregação de ambientes.

Exemplo:

```text
Administrador
   └── Acesso completo

Gerente
   ├── Vendas
   ├── Estoque
   ├── Analytics
   └── Relatórios

Operador
   ├── PDV
   └── Consultas básicas
```

---

# 🧠 Evolução do ERP

A principal proposta da plataforma pode ser representada por quatro níveis:

```text
                 RETAIL INTELLIGENCE
                          ▲
                          │
                 ┌─────────────────┐
                 │   PRESCRIPTIVE  │
                 │ "O que fazer?"  │
                 └─────v──▲────────┘
                          │
                 ┌────────┴────────┐
                 │   PREDICTIVE    │
                 │"O que ocorrerá?"│
                 └────────▲────────┘
                          │
                 ┌────────┴────────┐
                 │    DIAGNOSTIC   │
                 │   "Por que?"    │
                 └────────▲────────┘
                          │
                 ┌────────┴────────┐
                 │   DESCRIPTIVE   │
                 │ "O que houve?"  │
                 └─────────────────┘
```

### ERP tradicional

> O que aconteceu?

### Analytics

> Por que aconteceu?

### Machine Learning

> O que provavelmente acontecerá?

### IA / Decision Intelligence

> O que devemos fazer?

---

# 🚀 Roadmap

## Fase 1 — ERP Core

- [x] Cadastro de produtos (campos principais, variantes por SKU, validações e manutenção operacional)
- [x] Clientes (cadastro compartilhado, busca paginada, validação de CPF/CNPJ, perfil e histórico)
- [x] Fornecedores (cadastro operacional básico)
- [x] PDV (checkout, pagamento dividido, quantidade fracionada, desconto, cancelamento e sessão de caixa)
- [ ] Estoque
- [x] Compras (pedido e recebimentos parciais, estoque e contas a pagar por entrada)
- [ ] Financeiro

## Fase 2 — Analytics

- [ ] Data Warehouse
- [ ] Dashboards
- [ ] KPIs
- [ ] Curva ABC
- [ ] Análise de vendas
- [ ] Análise de estoque
- [ ] Análise de clientes

## Fase 3 — Machine Learning

- [ ] Previsão de demanda
- [ ] Previsão de vendas
- [ ] Reposição inteligente
- [ ] Detecção de anomalias
- [x] Segmentação derivada das vendas (critérios informativos, sem campanhas)
- [ ] Recomendação de produtos

## Fase 4 — MLOps

- [ ] Experiment Tracking
- [ ] Model Registry
- [ ] Model Deployment
- [ ] Monitoring
- [ ] Data Drift
- [ ] Model Drift
- [ ] Retraining

## Fase 5 — Generative AI

- [ ] AI Assistant
- [ ] Consulta em linguagem natural
- [ ] RAG
- [ ] Agentes
- [ ] Relatórios automáticos
- [ ] Explicação de previsões
- [ ] Recomendações inteligentes

---

# 🎯 Visão Final

A proposta deixa de ser simplesmente:

> **"um sistema para registrar vendas."**

E passa a ser:

> **"uma plataforma que transforma operações de varejo em inteligência para tomada de decisão."**

```text
                    ┌───────────────┐
                    │    OPERAÇÃO   │
                    └───────┬───────┘
                            ↓
                    ┌───────────────┐
                    │      ERP      │
                    └───────┬───────┘
                            ↓
                    ┌───────────────┐
                    │     DADOS     │
                    └───────┬───────┘
                            ↓
                  ┌───────────────────┐
                  │ ANALYTICS + BI    │
                  └─────────┬─────────┘
                            ↓
                  ┌───────────────────┐
                  │ MACHINE LEARNING  │
                  └─────────┬─────────┘
                            ↓
                  ┌───────────────────┐
                  │      GenAI        │
                  └─────────┬─────────┘
                            ↓
                  ┌───────────────────┐
                  │    DECISION       │
                  │   INTELLIGENCE    │
                  └───────────────────┘
```

---

## 💡 Possível posicionamento do projeto

**Retail ERP & Intelligence Platform**

> *From transactional data to intelligent decisions.*

Ou, em português:

> **Do dado transacional à decisão inteligente.**




## Background Jobs

## Onde o se encaixa

```text
                         ┌──────────────────────┐
                         │       FRONT-END      │
                         │  Web / React         │
                         └──────────┬───────────┘
                                    │
                                    ▼
                     ┌──────────────────────────┐
                     │         ERP              │
                     │                          │
                     │ • Usuários               │
                     │ • RBAC                   │
                     │ • ERP                    │
                     │ • Cadastros              │
                     │ • Pedidos                │
                     │ • Estoque                │
                     │ • Financeiro             │
                     │ • Auditoria              │
                     │ • Admin                  │
                     └────────────┬─────────────┘
                                  │
              ┌───────────────────┼───────────────────┐
              ▼                   ▼                   ▼
        PostgreSQL           Message Broker       Object Storage
              │                   │
              │                   ▼
              │                Workers
              │                   │
              │       ┌───────────┼────────────┐
              │       ▼           ▼            ▼
              │      ETL          ML          RAG
              │                   │            │
              │                   ▼            ▼
              │              MLflow       Vector DB
              │
              ▼
       Data Warehouse
              │
              ▼
         Analytics / BI
```


Isso permite que diferentes consumidores utilizem o ERP:

```text
Web
Mobile
Streamlit
AI Agent
BI
External Systems
```

---

## Background Jobs

Um ERP moderno terá várias tarefas que não deveriam bloquear uma requisição HTTP:

```text
Importação de produtos
Processamento de arquivos
Geração de relatórios
Treinamento de modelos
Atualização de embeddings
Forecast
Processamento de documentos
Envio de e-mails
```

Nesse ponto:

```text
ERP
   │
   ▼
Celery
   │
   ▼
Redis / RabbitMQ
   │
   ▼
Worker
```

funciona muito bem.

---


## Modular Monolith inicialmente

O núcleo transacional será um **monólito modular Django/DRF**. Cada módulo de negócio mantém seus casos de uso, regras e adaptadores. A aplicação é implantada como uma unidade; serviços FastAPI são processos separados apenas para ML e GenAI.

### Princípios internos por módulo

- **Clean Architecture** orienta as dependências: domínio no centro, casos de uso na aplicação e frameworks/banco nas bordas.
- **Ports & Adapters** define interfaces para entradas e dependências externas. DRF, tarefas e consumidores de eventos são adapters de entrada; PostgreSQL, broker, pagamentos, fiscal e serviços de ML/GenAI são adapters de saída.
- O domínio não importa Django, DRF, ORM, Celery, Redis ou SDKs de provedores. As implementações concretas são conectadas na composição da aplicação.
- Módulos se comunicam por casos de uso públicos e contratos/eventos definidos. Um módulo não acessa diretamente tabelas ou repositórios internos de outro.
- Django/DRF é a autoridade para escrita transacional. FastAPI consome contratos/APIs autenticadas do ERP e não grava diretamente no banco OLTP.
- ML, GenAI, BI e processamento demorado são consumidores externos ao núcleo; falhas nesses serviços não devem interromper vendas e demais operações essenciais.

Estrutura conceitual:

```text
retail_platform/
│
├── config/                         # composição, settings e rotas
│
├── apps/
│   └── sales/                      # repetir por domínio
│       ├── domain/                 # entidades e regras puras
│       ├── application/            # casos de uso e portas
│       ├── adapters/
│       │   ├── inbound/            # DRF, tarefas, eventos
│       │   └── outbound/           # ORM, APIs, broker
│       └── infrastructure/         # wiring e implementações Django
├── services/
│   ├── forecasting_api/            # FastAPI: ML e inferência
│   └── genai_api/                  # FastAPI: RAG e orquestração
│
└── workers/                        # tarefas assíncronas
```

FastAPI não duplica a API operacional do ERP: fica reservado para endpoints especializados de previsão/inferência e GenAI. A integração de volta ao ERP ocorre por API autenticada ou eventos, respeitando permissões e auditoria.

### Fase 1 — ERP Core: base executável

O repositório contém a base Django/DRF para catálogo, clientes, fornecedores, lojas, estoque, vendas, pedidos de canal, compras e financeiro. O checkout registra a venda e baixa estoque em uma transação; aceita pagamento dividido e cria contas a receber somente para parcelas a prazo. Pedidos omnichannel são registrados separadamente, reservam estoque e só viram venda depois da conclusão do atendimento e da confirmação interna do pagamento. O recebimento de compra movimenta estoque e cria conta a pagar em uma transação. Ajustes de inventário exigem motivo, registram o usuário e impedem saldo negativo. O cancelamento de venda repõe o estoque, cancela parcelas a prazo em aberto e registra reembolsos pendentes; reembolsos Mercado Pago exigem uma ação financeira explícita para enviar ao gateway.

```powershell
$env:UV_CACHE_DIR = "$PWD/.uv-cache"
uv sync
uv run python src/erp_varejo/manage.py migrate
uv run python src/erp_varejo/manage.py seed_rbac
uv run python src/erp_varejo/manage.py sync_omnichannel_permissions
uv run python src/erp_varejo/manage.py createsuperuser
uv run python src/erp_varejo/manage.py runserver
```

Depois de iniciar o servidor e entrar com um usuário autorizado, abra `http://127.0.0.1:8000/operacao/` para testar a **interface operacional** como usuário da loja. Ela oferece painel, frente de caixa, pedidos de canal com reserva e atendimento, vendas e devoluções parciais, consulta e ajuste de estoque, financeiro e prontidão fiscal NFC-e. As operações chamam a mesma API autenticada do ERP; a tela mostra o workspace da empresa, permite selecionar a loja ativa e envia `X-ERP-Store-ID`, enquanto o backend valida acesso e permissões. No workspace de Demonstração, integrações reais com gateway e transmissão NFC-e são bloqueadas.

No **Financeiro**, usuários autorizados podem liquidar recebíveis e contas a pagar informando método e referência. A API grava valor liquidado, método, referência, data e responsável; para recebíveis, o valor é o saldo após créditos de devolução. Uma tentativa Mercado Pago pendente, em criação, cancelamento ou revisão bloqueia a baixa manual até conciliação/cancelamento, e pagamentos Mercado Pago só são reconhecidos pela integração. A lista destaca títulos vencidos, status do gateway e dados da liquidação. Em loja operacional fora da Demonstração, usuários com as permissões correspondentes podem iniciar checkout e consultar/concluir a conciliação; no workspace de Demonstração, chamadas reais ao gateway permanecem bloqueadas.

No PDV, a busca de cliente consulta nome, documento, e-mail e telefone; a lista de clientes é paginada. A venda aceita quantidades fracionadas, desconto por item, múltiplas formas de pagamento e vencimento para parcelas a prazo. O leitor de código de barras funciona como teclado: mantenha o foco no campo de busca e confirme o código com Enter. Selecione o terminal e abra sua sessão antes de concluir venda. Cada sessão registra fundo inicial, operador e horário; no fechamento, calcula entradas e saídas em dinheiro, compara o valor esperado com o contado e salva diferença e observações. Cada loja pode ter sessões abertas simultaneamente em terminais diferentes. `sales.manage_cashregister` permite cadastrar ou desativar PDVs; `sales.open_cashsession` e `sales.close_cashsession` controlam as sessões.

O financeiro fica em **Operação → Financeiro**. O escopo pode ser a loja ativa ou o workspace inteiro, limitado às lojas acessíveis ao usuário. Movimentos de vendas, liquidações, reembolsos confirmados e caixa alimentam o fluxo sem duplicidade. Despesas diretas exigem conta do plano, competência, forma de pagamento e descrição; aceitam centro de custo e, em dinheiro, exigem sessão aberta. Nas baixas de recebíveis e pagáveis, informe a data efetiva de pagamento; o sistema conserva também o instante em que a baixa foi registrada. O plano de contas e os centros são hierárquicos por workspace; um centro marcado como padrão da loja recebe a receita e o CMV dessa filial na visão por centro. Endpoints: `GET/POST /api/v1/finance/accounts/`, `GET/POST /api/v1/finance/cost-centers/`, `GET /api/v1/finance/dre/statement/?from=AAAA-MM-DD&to=AAAA-MM-DD&scope=store` (ou `scope=workspace&workspace_id={id}`), além de `GET /api/v1/finance/cash-flow/` e `/summary/`. `POST /api/v1/finance/cash-flow/` requer `finance.create_financialtransaction`; as consultas exigem `finance.view_financialtransaction`; manutenção das classificações requer `finance.manage_chartofaccount` e `finance.manage_costcenter`.

A DRE permite escolher **Regime de competência** ou **Regime de caixa** (`basis=competence|cash`). Na competência, usa vendas concluídas, devoluções registradas, CMV calculado pelos snapshots de custo dos itens, despesas manuais pela competência e contas a pagar avulsas pela data de competência informada (inclusive quando ainda abertas). No caixa, receitas reconhecidas e despesas operacionais seguem os movimentos financeiros na data efetiva; contas a receber e a pagar liquidadas usam a `payment_date`. Abertura de caixa e diferenças de caixa não são tratadas como receita. O CMV e a devolução de estoque continuam reconhecidos pela data da venda/devolução física, pois representam a baixa/retorno do estoque, não o movimento do dinheiro. Compras de estoque e suas liquidações não são despesas até que os itens sejam vendidos. A resposta aponta snapshots ausentes, despesas sem conta e centros não atribuídos. Impostos, tarifas financeiras e outras receitas ainda dependem de integração/classificação próprias. A demonstração não substitui a escrituração contábil oficial.

O DRF aceita `page_size` nas listas, limitado a 500 registros por página; a interface percorre as páginas necessárias para carregar catálogos e movimentos, e oferece navegação própria na lista principal de clientes.

O cadastro operacional das filiais fica em **Operação → Configurações** (ícone de engrenagem). Usuários com `inventory.view_store` veem a tela; `inventory.add_store` permite cadastrar uma filial e `inventory.change_store` permite editar dados e ativar/desativar lojas. No primeiro cadastro, o usuário precisa ter também um registro ativo em **Acessos por workspace** para escolher a empresa/rede; a criação concede automaticamente acesso operacional do usuário à nova loja. O cadastro inclui código único por workspace, contato, endereço e fuso horário. A API usada pela tela é `GET/POST /api/v1/stores/`, `GET/PATCH /api/v1/stores/{id}/` e `GET /api/v1/workspaces/` (lista somente os workspaces acessíveis para cadastro). A gestão de acessos por workspace continua no Django Admin.

Em **Operação → Estoque**, o usuário pode consultar saldo físico, reservado e disponível (incluindo produtos ativos sem saldo, exibidos como zero), limites mínimo/máximo, registrar ajustes, filtrar movimentações por data/tipo/produto, executar inventários e acompanhar transferências. Ações aparecem conforme o estado e as permissões RBAC. Inventário exige `inventory.add_inventorycount` para criar, `inventory.complete_inventorycount` para aplicar e `inventory.cancel_inventorycount` para cancelar. A API de movimentações aceita `kind`, `search`, `from` e `to`; inventários usam `/api/v1/inventory/counts/` e transferências aceitam quantidade recebida e justificativa de divergência.

O **QA Studio**, em `http://127.0.0.1:8000/qa/`, continua disponível para inspeção de requisições e respostas, atalhos de cenários e diagnóstico. As duas telas seguem o padrão do CDMS com dock de navegação e Material Symbols.

### Logs operacionais e diagnóstico

O Django escreve logs operacionais no console. Cada resposta inclui `X-Request-ID`; em erros de API o mesmo identificador também aparece no corpo JSON quando a resposta tem formato de objeto. O QA Studio mostra esse ID junto ao status e ao tempo da chamada. Use o ID para localizar a linha `http_request` e eventos associados de integração nos logs. O middleware registra método, caminho sem query string, status, duração, usuário e loja; não registra corpo da requisição, cookies, tokens ou credenciais. Logs de Mercado Pago registram operação, status HTTP, duração e possibilidade de retry, sem gravar payload ou chave idempotente. `ERP_LOG_LEVEL` altera o nível dos logs (padrão `INFO`).

Na liquidação manual de recebíveis/contas a pagar, `POST .../{id}/mark-paid/` aceita `{ "payment_method": "PIX", "payment_reference": "..." }`. Métodos locais aceitos: `MANUAL`, `CASH`, `PIX`, `CARD`, `BANK_TRANSFER` e `OTHER`. A referência é opcional. Para recebíveis, `MERCADO_PAGO` não pode ser informado manualmente: a confirmação vem do webhook ou da ação `finance/mercadopago-attempts/{id}/reconcile/`. Permissões `finance.settle_receivable`, `finance.settle_payable`, `finance.create_payment_checkout` e `finance.reconcile_mercadopagoattempt` controlam as ações correspondentes.

Para preparar um workspace isolado para QA, crie o usuário e execute:

```powershell
uv run python src/erp_varejo/manage.py seed_rbac
uv run python src/erp_varejo/manage.py sync_omnichannel_permissions
uv run python src/erp_varejo/manage.py sync_demo_catalog_permissions
uv run python src/erp_varejo/manage.py seed_demo_workspace --username qa_user
```

O comando cria a loja `DEMO`, concede acesso a ela para o usuário indicado e associa o perfil `DEMO_QA`. Ele prepara catálogo, cliente, fornecedor e saldo inicial, além dos cenários `DEMO-PARTIAL-RETURN-001` (venda com devolução parcial já registrada), `DEMO-SPLIT-PAYMENT-001` (pagamento dividido e NFC-e em rascunho), `DEMO-ON-ACCOUNT-001` (recebível em aberto), `DEMO-PURCHASE-OPEN-001` (pedido aguardando recebimento) e `DEMO-PURCHASE-RECEIVED-001` (compra recebida com conta a pagar). No workspace isolado, o comando configura uma regra demonstrativa de 1 ponto por real e prepara o ledger para as vendas de exemplo, permitindo à QA conferir créditos e estornos. Essa regra é exclusiva do `DEMO`; outros workspaces permanecem desativados até decisão comercial. O comando é idempotente e não apaga transações de QA existentes. Cadastros demo são separados dos operacionais; checkout em dinheiro/PIX, recebimento de compras, liquidação local de contas e devoluções podem ser exercitados. A console inclui também tentativas negativas de estoque insuficiente e devolução acima do saldo, que devem ser rejeitadas sem gravar a operação. Checkout, cancelamento, conciliação e reembolso Mercado Pago reais são bloqueados no demo. A preparação NFC-e continua limitada à homologação, gera apenas um documento local e não transmite à SEFAZ.

O ambiente local usa SQLite por padrão. Para PostgreSQL, configure `DB_ENGINE=django.db.backends.postgresql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` e `DB_PORT`. Configure `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false` e `DJANGO_ALLOWED_HOSTS` fora do desenvolvimento local.

Rotas principais, sob `/api/v1/` (autenticação obrigatória):

- `products/`, `customers/`, `suppliers/`, `stores/`
- `inventory/balances/`, `inventory/movements/`
- `inventory/adjustments/` (POST com motivo e variação positiva ou negativa)
- `sales/checkout/` (POST) e `sales/` (consulta)
- `orders/` (pedidos de canal, eventos e ações de reserva, separação, atendimento, pagamento, conclusão e cancelamento)
- `sales/{id}/cancel/` (POST com motivo; cria reembolso pendente para pagamentos já recebidos)
- `sales/{id}/returns/` (GET/POST; devolução parcial por item da venda)
- `purchases/` (POST/consulta) e `purchases/{id}/receive/` (POST)
- `finance/receivables/` (GET/POST; cadastro avulso exige `customer`, `store`, `account`, `reference`, `amount` e `due_date`; consulta aceita `customer`, `status`, `due_date_from/to` e `payment_date_from/to`), `finance/payables/` e `.../{id}/mark-paid/` (POST com `payment_date`)
- `cash-registers/` (consulta e cadastro RBAC de terminais por loja)
- `finance/cash-flow/` (consulta e registro de despesas) e `finance/cash-flow/summary/` (totais do período)
- `finance/receivables/{id}/mercadopago-checkout/` (POST; retorna `checkout_url`)
- `finance/mercadopago-attempts/` (consulta tentativas) e `.../{id}/reconcile/` (POST; consulta a order no provedor)
- `finance/mercadopago-attempts/{id}/cancel/` (POST; cancela order ainda não paga)
- `sales/{id}/refunds/{refund_id}/process/` (POST; envia ou retenta o reembolso Mercado Pago)
- `sales/{id}/refunds/{refund_id}/reconcile/` (POST; consulta o estado de reembolso no provedor)
- `/webhooks/mercadopago/` (POST; configure como webhook do tópico Order)

### Mercado Pago e RBAC

O checkout Mercado Pago usa Orders API do Checkout Pro. Cada tentativa tem referência externa e chave de idempotência; uma cobrança só liquida o recebível depois de validar HMAC do webhook, consultar a order na API do Mercado Pago e comparar valor e moeda. Tentativas guardam estado, respostas resumidas, contagem de chamadas e erro, e podem ser reconciliadas pelo endpoint financeiro. ([criar order](https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-pro/create-order/post), [consultar order](https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-pro/get-order/get)). As notificações precisam ser habilitadas para Order e enviadas por HTTPS; o ERP valida `x-signature` e responde idempotentemente ([webhooks de Orders](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/notifications)).

Falhas de checkout ficam registradas como `FAILED`; repetir a chamada reutiliza a mesma tentativa/chave quando não há order criada. Quando o gateway confirma cobrança fora do saldo atual (por exemplo, após cancelamento ou crédito do recebível), a conciliação abre reembolso local pendente para análise. O serviço não liquida silenciosamente valores divergentes.

O processamento de reembolso envia `POST /v1/orders/{order_id}/refund` com chave de idempotência. Reembolsos parciais levam o ID da transação e o valor; o ERP mantém estados `PENDING`, `PROCESSING`, `FAILED` ou `REFUNDED`, registra falhas e permite retentar com a mesma chave ou consultar um reembolso já identificado ([referência de reembolso de order](https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-pro/refund-order/post)). A order pode ser cancelada enquanto não paga; a API do Mercado Pago só aceita cancelar nos estados `created` ou `action_required` ([cancelar order](https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-pro/cancel-order/post)). A confirmação manual no Django Admin continua restrita a estornos realizados fora do Mercado Pago.

Configure no ambiente do processo Django (não salve credenciais no Git):

```powershell
$env:MERCADO_PAGO_ACCESS_TOKEN = "APP_USR-..."
$env:MERCADO_PAGO_WEBHOOK_SECRET = "..."
```

No painel da aplicação Mercado Pago, configure a URL pública `https://seu-dominio/webhooks/mercadopago/` para o evento **Order** em cada ambiente.

A integração não foi chamada contra uma conta real; sem token e segredo, o endpoint de checkout retorna serviço indisponível. Para testar, use as credenciais e contas de teste do Mercado Pago e uma URL HTTPS pública para o webhook.

O comando `seed_rbac` cria/atualiza os grupos `RETAIL_ADMIN`, `STORE_MANAGER`, `SALES_OPERATOR`, `INVENTORY_OPERATOR`, `PURCHASING`, `FINANCE` e `AUDITOR`. Depois, atribua usuários aos papéis no Django Admin e conceda as lojas em **Acessos por loja**. Usuários sem loja ativa não veem dados transacionais; APIs e Admin filtram dados por loja. `RETAIL_ADMIN` pode gerenciar contas e atribuir papéis, mas as definições de permissões dos grupos são controladas por `seed_rbac` (ou por superusuário).

| Papel | Permissões centrais |
|---|---|
| `RETAIL_ADMIN` | Gerencia usuários e acessos por loja; atribui os papéis predefinidos |
| `STORE_MANAGER` | Opera vendas, compras, estoque e consulta financeiro |
| `SALES_OPERATOR` | Consulta catálogo/estoque, cadastra clientes, vende e registra devolução |
| `INVENTORY_OPERATOR` | Consulta estoque e recebe compras |
| `PURCHASING` | Mantém pedidos e fornecedores e recebe compras |
| `FINANCE` | Liquida contas, gera checkout Mercado Pago e confirma reembolsos |
| `FISCAL_ADMIN` | Mantém cadastros fiscais e parâmetros de homologação; sem permissão de transmissão |
| `AUDITOR` | Consulta dados sem alterar operações |

**Integração fiscal selecionada:** NFC-e 65 direta para SEFAZ-SC com certificado A1. A emissão está bloqueada pelas configurações fiscais e pelo credenciamento estadual descritos na seção Fiscal; o módulo não deve declarar uma NFC-e autorizada sem resposta de autorização da SEFAZ.

O módulo fiscal agora mantém:

- `FiscalIssuerProfile`: identificação, regime e endereço do emitente por loja, além da referência do credenciamento/autorização PAF;
- `FiscalNfceConfig`: série, sequência, CSC ID e referências externas para os segredos CSC/A1, separadas por homologação/produção;
- `ProductFiscalData` e `FiscalTaxRule`: NCM, CEST, origem/unidade e códigos/regras tributárias por produto, emitente e operação;
- `FiscalPaymentMapping`: mapeamento da forma de pagamento do ERP para `tPag`, informado pelo responsável fiscal;
- `FiscalDocument`, `FiscalDocumentLine` e `FiscalDocumentPayment`: ciclo, pendências, protocolo/XML da SEFAZ e snapshots dos itens/pagamentos da venda, incluindo o código `tPag` mapeado.

Cadastros fiscais operacionais estão escopados pela loja e disponíveis em `fiscal/issuers/`, `fiscal/nfce-configs/`, `fiscal/product-data/`, `fiscal/tax-rules/` e `fiscal/payment-mappings/`. Envie `X-ERP-Store-ID` para selecionar a filial; o backend deriva dela o workspace da empresa. O grupo `FISCAL_ADMIN` recebe permissões para esses cadastros e para preparar documentos, mas não para transmitir ou cancelar NFC-e. Campos numéricos validam o formato (CNPJ, IBGE, CEP, NCM, CEST, CFOP e códigos de situação); os valores fiscais precisam ser definidos pelo contador. Os campos CSC e certificado armazenam somente referências de segredos, nunca os segredos.

`GET /api/v1/fiscal/documents/readiness/` retorna a lista de pendências do emitente, configuração de homologação, produtos com estoque e todas as formas de pagamento suportadas. `POST /api/v1/fiscal/documents/prepare/` com `{"sale_id": 1}` gera ou atualiza o documento local em homologação, preserva o retrato da venda e retorna `DRAFT` com `validation_issues` quando faltam dados; com os cadastros completos, retorna `READY`. Nenhum endpoint de transmissão está registrado, não há assinatura/XML de envio nem reserva de numeração, e os estados `AUTHORIZED` e `CANCELLED` só podem ser definidos por uma futura resposta confirmada da SEFAZ.

Exemplo de checkout com pagamento dividido:

Este exemplo supõe que os itens, pelos preços cadastrados, totalizam R$ 70,00.

```json
{
  "reference": "PDV-000001",
  "store_id": 1,
  "customer_id": 1,
  "items": [{"product_id": 1, "quantity": "2.000", "discount": "0.00"}],
  "payments": [
    {"method": "PIX", "amount": "50.00"},
    {"method": "ON_ACCOUNT", "amount": "20.00", "due_date": "2026-12-20"}
  ]
}
```

A soma de `payments[].amount` deve ser igual ao total calculado com os preços cadastrados. `ON_ACCOUNT` exige cliente e vencimento.

Cancelamento usa `POST /api/v1/sales/{id}/cancel/` com `{"reason": "Motivo do cancelamento"}`. O reembolso fica pendente e só deve ser confirmado no Admin após a devolução financeira ter sido realizada. Liquidações de contas também registram usuário e horário.

Devolução parcial usa `POST /api/v1/sales/{id}/returns/` com `reason` e uma lista de `items`, cada um contendo `sale_item_id` e `quantity`. O sistema limita a quantidade ao saldo não devolvido, repõe o estoque e calcula o valor proporcional ao preço e desconto originais. O valor compensa primeiro contas a receber em aberto; qualquer excedente vira reembolso pendente, sem movimentar dinheiro automaticamente.

```json
{
  "reason": "Produto devolvido pelo cliente",
  "items": [{"sale_item_id": 12, "quantity": "1.000"}]
}
```

Esta entrega é a fundação da Fase 1. O adapter Mercado Pago está configurado por ambiente e aguarda credenciais/webhook para homologação. A emissão NFC-e-SEFAZ/SC depende do credenciamento de PAF-NFC-e, cadastro fiscal, CSC, A1 e validação em homologação; ainda não emite documentos. O RBAC inclui grupos, permissões por operação e escopo de loja.
