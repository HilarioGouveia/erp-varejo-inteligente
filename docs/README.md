# Retail Intelligence Platform — SDDs v1.1

Pacote de sete especificações Markdown atualizado com Django/DRF no core ERP e Prophet como candidato de forecasting.

## Importante sobre fidelidade documental
Os SDD-006 e SDD-007 são revisões consolidadas do conteúdo disponibilizado na conversa, não transcrições integrais de todas as suas seções anteriores. Os textos integrais dos SDD-001 a SDD-005 não foram fornecidos nem localizados; esses cinco documentos são **versões reconstruídas** a partir do contexto disponível, com escopo e decisões atualizados. Para um diff fiel e preservação de todas as seções originais, será necessário fornecer os arquivos originais.

## Alterações centrais
1. **Arquitetura do ERP:** monólito modular por domínio, com princípios de Clean Architecture e Ports & Adapters em cada módulo.
2. **Django + DRF:** núcleo transacional, identidade, RBAC, auditoria e APIs de negócio; autoridade para escritas no ERP.
3. **FastAPI:** serviços especializados de ML (forecasting/inferência) e GenAI (RAG/orquestração); sem acesso direto de escrita às tabelas OLTP.
4. **Prophet:** candidato de previsão, comparado com baseline sazonal e alternativas por backtesting e métricas.
5. **Celery, PostgreSQL, MLflow e Streamlit:** responsabilidades separadas entre operação, tarefas, dados e analytics.
6. **Governança:** isolamento por organização, trilha de auditoria, aprovação humana e controle de leakage.

## Decisão arquitetural vigente

O **SDD-002** é a referência para a arquitetura interna do ERP. Menções anteriores a FastAPI como API do ERP, ou a SQLAlchemy como ORM transacional, são substituídas por Django/DRF e ORM do Django no núcleo. FastAPI fica restrito às APIs especializadas de ML e GenAI. Os módulos do ERP devem manter domínio e casos de uso independentes dos frameworks, com portas e adaptadores explícitos. Esta decisão atualiza a arquitetura proposta; não afirma que a implementação já existe.

## Índice
- [SDD-001](SDD-001.md) — Foundation & System Architecture
- [SDD-002](SDD-002.md) — ERP Core & Transactional Domain
- [SDD-003](SDD-003.md) — Retail Business Modules
- [SDD-004](SDD-004.md) — API, Integration & Security
- [SDD-005](SDD-005.md) — Data Platform, Warehouse & Analytics
- [SDD-006](SDD-006.md) — Machine Learning, Forecasting & MLOps
- [SDD-007](SDD-007.md) — GenAI, RAG & Intelligent Assistant
