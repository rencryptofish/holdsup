"""Run three independent readings of Situational Awareness against the local package."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import urlopen

from holdsup import (
    Analyzer,
    Argument,
    Review,
    bounds,
    check_entailment,
    compare_precision,
    compare_views,
    probability_bounds,
)

ROOT = Path(__file__).resolve().parent
CASES = ("trajectory", "power", "institutions")
SWITCHES = (
    "sustain",
    "transfer",
    "autonomy",
    "deploy",
    "compress",
    "leap",
    "data_wall",
    "serial_limit",
)
OUTCOMES = ("growth", "expert", "agent", "agi_2027", "fleet", "fast", "super_2030")


def load_case(name):
    argument = Argument.from_json((ROOT / f"{name}.json").read_bytes())
    review = Review.from_json((ROOT / f"{name}.review.json").read_bytes())
    return argument, review


class ArticleText(HTMLParser):
    """Keep only the article. Ignore markup and normalize whitespace for matching."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.active = False
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag == "article":
            self.active = True
        if tag in ("style", "script"):
            self.skip = True
        if tag in ("li", "p", "br", "figcaption", "h1", "h2", "h3"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag == "article":
            self.active = False
        if tag in ("style", "script"):
            self.skip = False

    def handle_data(self, data):
        if self.active and not self.skip:
            self.parts.append(data)

    def extract(self, page):
        self.feed(page)
        self.close()
        return " ".join("".join(self.parts).split())


def verify_doe(cluster_html):
    """Follow only the two named citation links and read the consumption row."""
    if not shutil.which("pdftotext"):
        raise SystemExit("--verify-doe requires Poppler's pdftotext")
    article, review = load_case("power")
    findings = {}
    for item in review.evidence:
        if item.claim not in {"oregon", "washington"}:
            continue
        url = item.source
        if not url.startswith("https://www.energy.gov/") or f'href="{url}"' not in cluster_html:
            raise ValueError(f"Missing DOE citation for {item.claim}")
        with urlopen(url, timeout=25) as response:
            pdf = response.read()
        first = subprocess.run(
            ["pdftotext", "-f", "1", "-l", "1", "-", "-"],
            input=pdf,
            capture_output=True,
            timeout=30,
            check=True,
        ).stdout.decode("utf-8")
        value = re.search(
            r"Annual Energy Consumption\s+Electric Power:\s*([\d.]+)\s*TWh", first
        )
        reported = re.search(r"(\d+) TWh", article.claims[item.claim].quote)
        if not value or not reported or item.claim not in first.lower():
            raise ValueError(f"Recheck the geography, field or units for {item.claim}")
        actual, cited = float(value[1]), int(reported[1])
        stance = "supports" if round(actual) == cited else "contradicts"
        if stance != item.stance:
            raise ValueError(f"Evidence changed for {item.claim}. Review the source again.")
        findings[item.claim] = {"essay_twh": cited, "profile_twh": actual, "stance": stance}
    return findings


def verify_anchors(include_doe=False):
    """Check short anchors on their specific pages. Never store the full articles."""
    sources = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    pages = []
    citations = {}
    for url in sources["pages"]:
        if not url.startswith("https://situational-awareness.ai/"):
            raise ValueError(f"Unexpected URL {url}")
        with urlopen(url, timeout=25) as response:
            page = response.read().decode("utf-8")
        article = ArticleText().extract(page)
        if include_doe and url.endswith("/racing-to-the-trillion-dollar-cluster/"):
            citations = verify_doe(page)
        if not article:
            raise ValueError(f"No article text at {url}")
        pages.append(article)
    count = 0
    for name in CASES:
        anchors = sources["anchors"][name]
        arg = Argument.from_extraction(
            (ROOT / f"{name}.json").read_bytes(), source="\n\n".join(pages)
        )
        if set(anchors) != {k for k, c in arg.claims.items() if c.origin == "stated"}:
            raise ValueError(f"Missing or extraneous anchors for {name}")
        for key, index in anchors.items():
            if arg.claims[key].quote not in pages[index]:
                raise ValueError(f"Wrong page for {name}.{key}")
            count += 1
    results = {"pages": len(pages), "verified_anchors": count}
    if include_doe:
        if set(citations) != {"oregon", "washington"}:
            raise ValueError("Expected both state profiles")
        results["state_profiles"] = citations
    return results


def quantitative_probes(review):
    """Stronger readings and explicit stress tests. None of these is an author quote."""
    bands = review.checks["add_bands"].model_dump(exclude_defaults=True)
    slots = review.checks["count_slots"].model_dump(exclude_defaults=True)
    probes = {
        "bands_force_best_guess": {**bands, "conclusion": "hardware + efficiency >= 5"},
        "bands_match_past_minimum": {**bands, "conclusion": "hardware + efficiency >= 4.5"},
        "rounded_inputs_buy_100m_streams": {
            **slots,
            "conclusion": "labor >= 100000000 * per_worker",
        },
        "serial_floor_exceeds_one_year": {
            "symbols": {"fraction": "real", "duration_years": "real"},
            "premises": {
                "serial_limit": "fraction > 0.1 and fraction <= 1",
                "fixed_work": "duration_years >= 10 * fraction",
            },
            "conclusion": "duration_years > 1",
        },
        "continuous_100gw": {
            "symbols": {"hours": "int", "twh": "real"},
            "premises": {"year": "hours == 8760", "load": "twh == 100 * hours / 1000"},
            "conclusion": "twh == 876",
        },
        "domestic_100gw_fits_iea_base_case": {
            "symbols": {"hours": "int", "us_total": "real"},
            "premises": {
                "full_year": "hours == 8760",
                "iea_2030_us_data_centres": "us_total == 426",
            },
            "conclusion": "100 * hours / 1000 <= us_total",
        },
    }
    return {
        name: {"check": spec, "result": check_entailment(spec).model_dump()}
        for name, spec in probes.items()
    }


def corrected_power(argument, review):
    """Test a separately labeled repair. Never overwrite the cited text or veto."""
    arg, rev = argument.model_dump(), review.model_dump()
    arg["claims"]["oregon"] = {
        "speaker": "Case reviewer",
        "origin": "reconstructed",
        "proposition": "The cited Oregon DOE profile lists 46.7 TWh annual electricity use.",
        "kind": "correction",
    }
    for item in rev["evidence"]:
        if item["claim"] == "oregon":
            item["stance"] = "supports"
            item["note"] = "DOE page 1 verifies the replacement number."
    arg["steps"]["compare_oregon"]["warrant"] = (
        "Use the corrected Oregon reference and the same 90% threshold."
    )
    rev["checks"]["compare_oregon"]["premises"]["oregon"] = "state == 46.7"
    return compare_views(
        argument,
        review,
        repair={
            "argument": arg,
            "review": rev,
            "description": "Replace the cited Oregon consumption with the profile reading.",
            "scope_cost": "Uses the profile directly. This no longer tests the number printed in the essay.",
        },
    )


def scenario_queries(engine):
    template = json.loads((ROOT.parent / "queries/population.json").read_text(encoding="utf-8"))
    summaries = {}
    for target in ("agi_2027", "super_2030"):
        support = engine.robust(target=target, candidates=list(SWITCHES))
        toy = probability_bounds(engine, {**template, "target": target})
        if not support.complete or toy.status != "bounded":
            raise RuntimeError("The example needs a complete scenario search and finite bounds")
        summaries[target] = {
            "coverage": support.coverage,
            "conditions": [item.model_dump() for item in support.conditions],
            "population": toy.query.population,
            "review_acceptance": {
                "lower": toy.lower,
                "upper": toy.upper,
                "independent": toy.independent,
            },
        }
    return summaries


def truth_table(engine):
    """All 256 scenarios evaluated by HoldsUp. Rows use the bit order of SWITCHES."""
    table = []
    for mask in range(1 << len(SWITCHES)):
        granted = [key for pos, key in enumerate(SWITCHES) if mask & (1 << pos)]
        report = engine.evaluate(assume=granted, explore=False)
        accepted = sum(
            1 << i for i, key in enumerate(OUTCOMES) if report.claims[key].label == "in"
        )
        table.append(accepted)
    return {"inputs": SWITCHES, "outputs": OUTCOMES, "accepted_masks": table}


def alternate_reviews(argument, review):
    """Distinguish a change of evidence from a change of review standard."""
    role = argument.model_copy(update={"thesis": "agi_2027"})
    historical = Analyzer(role, review, as_of="2024-06-30").evaluate()
    stricter = review.model_dump()
    stricter["assessments"]["substitution"].update(
        sufficiency="open",
        reason="Require evidence that the same system integrates both abilities in one role.",
    )
    return {
        "without_later_task_evidence": historical.sensitivity.minimal_assumptions,
        "require_integrated_demo": Analyzer(role, stricter)
        .evaluate()
        .sensitivity.minimal_assumptions,
    }


def run():
    results = {}
    for name in CASES:
        argument, review = load_case(name)
        engine = Analyzer(argument, review)
        report = engine.evaluate()
        targets = {
            "trajectory": ("envelope", "agi_2027", "slots", "fast", "super_2030"),
            "power": ("energy", "oregon", "state_scale"),
            "institutions": ("engagement", "project_2028"),
        }[name]
        summaries = {}
        for key in targets:
            # Recompute with the target as thesis so it can never be granted directly.
            target = (
                report
                if key == report.thesis
                else Analyzer(argument.model_copy(update={"thesis": key}), review).evaluate()
            )
            summaries[key] = {
                "status": target.verdict,
                "via": target.claims[key].supporting_steps,
                "minimal_grants": target.sensitivity.minimal_assumptions,
                "pivotal_withdrawals": target.sensitivity.pivotal_withdrawals,
                "skipped": target.sensitivity.skipped,
            }
        results[name] = {
            "size": {
                "claims": len(report.claims),
                "steps": len(report.steps),
                "objections": len(report.objections),
            },
            "thesis": report.thesis,
            "targets": summaries,
            "logic": {k: s.logic.status for k, s in report.steps.items() if s.logic},
            "warnings": report.warnings,
        }
        if name == "trajectory":
            results[name]["probes"] = quantitative_probes(review)
            results[name]["scenarios"] = truth_table(engine)
            results[name]["role_alternatives"] = alternate_reviews(argument, review)
            results[name]["robustness"] = scenario_queries(engine)
            five = results[name]["probes"]["bands_force_best_guess"]["check"]
            results[name]["efficiency_boundary"] = {
                str(h): bounds(
                    five, "efficiency", given=[f"hardware == {h}"], require_conclusion=True
                ).minimum.value
                for h in (2, 3)
            }
        if name == "institutions":
            results[name]["joint_withdrawals"] = [
                s.on for s in engine.withdrawals(target="engagement").minimal
            ]
        if name == "power":
            views = corrected_power(argument, review)
            repair = views.with_repair
            results[name]["repair_cost"] = views.scope_cost
            results[name]["precision"] = {}
            for threshold in (90, 95):
                check = review.checks["compare_washington"].model_copy(deep=True)
                check.conclusion = f"100 * cluster >= {threshold} * state"
                result = compare_precision(
                    check, "washington", {"essay": "state == 92", "profile": "state == 92.3"}
                )
                results[name]["precision"][str(threshold)] = {
                    k: v.feasibility for k, v in result.results.items()
                }
            results[name]["after_correction"] = {
                "status": repair.verdict,
                "via": repair.claims["state_scale"].supporting_steps,
            }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-sources",
        action="store_true",
        help="also fetch the nine source pages to verify quote locations",
    )
    parser.add_argument(
        "--verify-doe",
        action="store_true",
        help="verify the nine pages and both DOE citations, using Poppler's pdftotext",
    )
    parser.add_argument(
        "--json", action="store_true", help="write machine-readable results to stdout"
    )
    args = parser.parse_args()
    results = run()
    if args.verify_sources or args.verify_doe:
        results["sources"] = verify_anchors(args.verify_doe)
    if args.json:
        print(json.dumps(results, indent=2))
        return
    if "sources" in results:
        print("Source match", results["sources"])
    for name in CASES:
        result = results[name]
        print(f"\n{name.upper()}")
        for key, target in result["targets"].items():
            print(f"  {key:<18} {target['status']}")
            for grants in target["minimal_grants"] or []:
                if grants:
                    print("    Requires " + " + ".join(grants))
        if name == "power":
            print("  Original routes   ", result["targets"]["state_scale"]["via"])
            print("  Corrected routes  ", result["after_correction"]["via"])
            print("  Precision by threshold", result["precision"])
        elif name == "trajectory":
            for target, summary in result["robustness"].items():
                print("  Robust conditions for", target, summary["conditions"])
                print("    Hypothetical review acceptance", summary["review_acceptance"])
        else:
            print("  Joint withdrawals for engagement", result["joint_withdrawals"])
    print("\nREVIEWER TESTS")
    for name, probe in results["trajectory"]["probes"].items():
        print(f"  {name:<39} {probe['result']['feasibility']}")


if __name__ == "__main__":
    main()
