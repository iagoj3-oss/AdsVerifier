#!/usr/bin/env python3
"""Classificador de conjuntos de anúncios do Meta Ads (Oceânica)."""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional

# Parâmetros do negócio
TICKET_MEDIO = 228.0
LUCRO_MEDIO_POR_VENDA = 74.60
CPA_IDEAL = 45.0
CPA_LIMITE = 55.0
ROAS_MINIMO = 4.5
ROAS_SAUDAVEL = 5.0


def parse_number(value: Optional[str]) -> Optional[float]:
    """Converte string numérica em float aceitando formatos BR/US."""
    if value is None:
        return None

    raw = str(value).strip()
    if not raw:
        return None

    for token in ("R$", "$", "%", " "):
        raw = raw.replace(token, "")

    # Se tiver ponto e vírgula, assume ponto como milhar e vírgula como decimal.
    if "." in raw and "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif "," in raw:
        raw = raw.replace(",", ".")

    try:
        return float(raw)
    except ValueError:
        return None


def first_available(row: Dict[str, str], options: Iterable[str], default: float = 0.0) -> float:
    """Retorna o primeiro campo existente que possa ser convertido para número."""
    lowered = {k.strip().lower(): k for k in row.keys()}
    for candidate in options:
        key = lowered.get(candidate.strip().lower())
        if key is None:
            continue
        parsed = parse_number(row.get(key))
        if parsed is not None:
            return parsed
    return default


def classify_row(spend: float, compras: float, cpa: float, roas: float, ctr_link: float, cliques_link: float) -> str:
    """Classifica a linha conforme regras definidas."""
    # Regras de desligamento primeiro (maior prioridade)
    if (cliques_link >= 50 and compras == 0) or (cpa > 60) or (roas < 3 and compras > 2):
        return "DESLIGAR"

    # Regras de observação
    if spend < 50 or (ctr_link > 1.2 and compras == 0):
        return "OBSERVACAO"

    # Regras de performance
    if compras >= 3 and cpa <= CPA_IDEAL and roas >= ROAS_SAUDAVEL:
        return "CORE"

    if compras >= 1 and cpa <= CPA_LIMITE and roas >= 4:
        return "CHALLENGER"

    return "OBSERVACAO"


def action_for_classification(classificacao: str) -> str:
    actions = {
        "CORE": "Escalar gradualmente (20-30%) e manter criativos vencedores",
        "CHALLENGER": "Manter em teste e otimizar segmentacao/criativos",
        "OBSERVACAO": "Coletar mais dados antes de decidir",
        "DESLIGAR": "Pausar conjunto e realocar verba",
    }
    return actions.get(classificacao, "Revisar")


def process_csv(input_path: Path, output_path: Path) -> None:
    with input_path.open("r", encoding="utf-8-sig", newline="") as f_in:
        reader = csv.DictReader(f_in)
        rows = list(reader)
        original_fields = reader.fieldnames or []

    if not rows:
        raise ValueError("CSV sem dados para processar.")

    result_rows: List[Dict[str, str]] = []
    counter = Counter()

    total_spend = 0.0
    total_compras = 0.0
    total_faturamento = 0.0

    for row in rows:
        spend = first_available(row, ["Valor usado (BRL)", "Amount spent (BRL)", "Valor usado", "Amount spent", "spend"]) 
        compras = first_available(row, ["Compras", "Purchases", "Resultados", "Results", "purchase"]) 
        receita = first_available(
            row,
            [
                "Valor de conversao de compras",
                "Purchase conversion value",
                "Valor de conversão de compras",
                "Website purchase conversion value",
                "Revenue",
            ],
            default=0.0,
        )

        cpa_raw = first_available(row, ["CPA", "Custo por compra", "Cost per purchase"], default=-1.0)
        roas_raw = first_available(row, ["ROAS", "Purchase ROAS", "Retorno sobre investimento em publicidade"], default=-1.0)
        ctr_link = first_available(row, ["CTR (link)", "CTR do link", "Link CTR"], default=0.0)
        cliques_link = first_available(row, ["Cliques no link", "Link clicks"], default=0.0)

        # Cálculos quando necessário
        faturamento_estimado = receita if receita > 0 else compras * TICKET_MEDIO
        cpa = cpa_raw if cpa_raw > 0 else (spend / compras if compras > 0 else 0.0)
        roas = roas_raw if roas_raw > 0 else (faturamento_estimado / spend if spend > 0 else 0.0)

        classificacao = classify_row(spend, compras, cpa, roas, ctr_link, cliques_link)
        acao = action_for_classification(classificacao)

        enriched = dict(row)
        enriched["compras"] = f"{compras:.2f}".rstrip("0").rstrip(".")
        enriched["spend"] = f"{spend:.2f}"
        enriched["faturamento_estimado"] = f"{faturamento_estimado:.2f}"
        enriched["cpa_calc"] = f"{cpa:.2f}"
        enriched["roas_calc"] = f"{roas:.2f}"
        enriched["classificacao"] = classificacao
        enriched["acao_recomendada"] = acao

        result_rows.append(enriched)
        counter[classificacao] += 1

        total_spend += spend
        total_compras += compras
        total_faturamento += faturamento_estimado

    output_fields = list(dict.fromkeys(original_fields + [
        "compras",
        "spend",
        "faturamento_estimado",
        "cpa_calc",
        "roas_calc",
        "classificacao",
        "acao_recomendada",
    ]))

    with output_path.open("w", encoding="utf-8", newline="") as f_out:
        writer = csv.DictWriter(f_out, fieldnames=output_fields)
        writer.writeheader()
        writer.writerows(result_rows)

    cpa_medio = total_spend / total_compras if total_compras > 0 else 0.0
    roas_medio = total_faturamento / total_spend if total_spend > 0 else 0.0

    print("\n=== Resumo da Classificacao Oceânica ===")
    print(f"Arquivo de entrada : {input_path}")
    print(f"Arquivo de saída   : {output_path}")
    print(f"Total de conjuntos : {len(result_rows)}")
    print(f"Spend total        : R$ {total_spend:.2f}")
    print(f"Compras totais     : {total_compras:.0f}")
    print(f"Faturamento estim. : R$ {total_faturamento:.2f}")
    print(f"CPA medio          : R$ {cpa_medio:.2f}")
    print(f"ROAS medio         : {roas_medio:.2f}")

    print("\nDistribuição por classificação:")
    for classe in ("CORE", "CHALLENGER", "OBSERVACAO", "DESLIGAR"):
        print(f"- {classe:<11}: {counter.get(classe, 0)}")

    print("\nReferências do negócio:")
    print(f"- Ticket medio           : R$ {TICKET_MEDIO:.2f}")
    print(f"- Lucro medio por venda  : R$ {LUCRO_MEDIO_POR_VENDA:.2f}")
    print(f"- CPA ideal / limite     : R$ {CPA_IDEAL:.2f} / R$ {CPA_LIMITE:.2f}")
    print(f"- ROAS minimo / saudavel : {ROAS_MINIMO:.2f} / {ROAS_SAUDAVEL:.2f}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Classifica conjuntos de anúncios do Meta Ads com base em CPA e ROAS."
    )
    parser.add_argument("input_csv", help="Caminho do CSV exportado do Meta Ads")
    parser.add_argument(
        "-o",
        "--output",
        help="Caminho do CSV classificado de saída (opcional)",
    )

    args = parser.parse_args()
    input_path = Path(args.input_csv)
    if not input_path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {input_path}")

    output_path = Path(args.output) if args.output else input_path.with_name(f"{input_path.stem}_classificado.csv")
    process_csv(input_path, output_path)


if __name__ == "__main__":
    main()
