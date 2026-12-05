"""Download the inputs build.py needs: LWSD's scenario PDFs and OSM data.

Usage: .venv/Scripts/python scripts/fetch.py
Source page: https://www.lwsd.org/realignment/december-2026-open-house-scenarios
"""
import os

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "lwsd-boundary-tool/0.1 (unofficial boundary lookup)"}

PDF_URLS = [
    "https://resources.finalsite.net/images/v1796169451/lwsdorg/uyglk4zq3fatgwv1x013/EastRedAreaCurrentMap.pdf",
    "https://resources.finalsite.net/images/v1796170100/lwsdorg/xx6lfavfnhpeftmrh95t/EastRedAreaScenarioAMap.pdf",
    "https://resources.finalsite.net/images/v1796170606/lwsdorg/trmr9qwbbjycrp8n3gfs/EastRedAreaScenarioBMap.pdf",
    "https://resources.finalsite.net/images/v1796170714/lwsdorg/aygtnfi8uxtl6oqzkxv8/EastRedAreaScenarioCMap.pdf",
    "https://resources.finalsite.net/images/v1796242137/lwsdorg/je5tjgaaiauohelo5x1c/JuanitaAreaCurrentMap.pdf",
    "https://resources.finalsite.net/images/v1796242257/lwsdorg/ccdnv2vtiqt5wmhbcljv/JuanitaAreaScenarioAMap.pdf",
    "https://resources.finalsite.net/images/v1796242536/lwsdorg/dp66wzvusots05nftwp4/JuanitaAreaScenarioBMap.pdf",
    "https://resources.finalsite.net/images/v1796242624/lwsdorg/gyjle2caqpvllx5wkqnv/JuanitaAreaScenarioCMap.pdf",
    "https://resources.finalsite.net/images/v1796243225/lwsdorg/goltaid8iz9hv71eranm/LWAreaCurrentMap.pdf",
    "https://resources.finalsite.net/images/v1796243273/lwsdorg/ycsp8ksalnbvulrbktnq/LWAreaScenarioAMap.pdf",
    "https://resources.finalsite.net/images/v1796243294/lwsdorg/alziosphul0q1qz2lgv7/LWAreaScenarioBMap.pdf",
    "https://resources.finalsite.net/images/v1796243309/lwsdorg/bbnhpgqhek4qiygvzby1/LWAreaScenarioCMap.pdf",
]
DESCRIPTION_URLS = [
    "https://resources.finalsite.net/images/v1796169264/lwsdorg/gxgifwt8jrd36kghauzd/EastlakeAreaDescriptionofCurrentSituation.pdf",
    "https://resources.finalsite.net/images/v1796406400/lwsdorg/fp2o64ygq1afepn6fkil/EastlakeAreaDescriptionofScenarioA.pdf",
    "https://resources.finalsite.net/images/v1796406370/lwsdorg/urtfshcqojnsmewrzvmr/EastlakeAreaDescriptionofScenarioB.pdf",
    "https://resources.finalsite.net/images/v1796406383/lwsdorg/ojvsjzuije1qer3iznbx/EastlakeAreaDescriptionofScenarioC.pdf",
    "https://resources.finalsite.net/images/v1796321706/lwsdorg/ueia0uny5a2qu1xd85ie/JuanitaAreaDescriptionofCurrentSituation.pdf",
    "https://resources.finalsite.net/images/v1796406319/lwsdorg/cvprqg3n82ohm7i4cgnc/JuanitaAreaDescriptionofScenarioA.pdf",
    "https://resources.finalsite.net/images/v1796406333/lwsdorg/miiq3v0w39meokcfvyle/JuanitaAreaDescriptionofScenarioB.pdf",
    "https://resources.finalsite.net/images/v1796406349/lwsdorg/oakybnv4m8njktzctsm5/JuanitaAreaDescriptionofScenarioC.pdf",
    "https://resources.finalsite.net/images/v1796243194/lwsdorg/lgcgdlf7iagsstcoul86/LWAreaDescriptionofCurrentSituation.pdf",
    "https://resources.finalsite.net/images/v1796406248/lwsdorg/slbi8o2te5v4eg5ulvrb/LWAreaDescriptionofScenarioA.pdf",
    "https://resources.finalsite.net/images/v1796406269/lwsdorg/cxgzi4331ikywuah26nm/LWAreaDescriptionofScenarioB.pdf",
    "https://resources.finalsite.net/images/v1796406290/lwsdorg/ieuyafofqeterkppcqvc/LWAreaDescriptionofScenarioC.pdf",
    "https://resources.finalsite.net/images/v1796406428/lwsdorg/rtwssmyqpbl8tzd3fwpn/RedmondAreaDescriptionofCurrentSituation.pdf",
    "https://resources.finalsite.net/images/v1796406187/lwsdorg/b5wiz5yrmd3t8tpevs8l/RedmondAreaDescriptionofScenarioA.pdf",
    "https://resources.finalsite.net/images/v1796406203/lwsdorg/qrlr8aycxtgtgafpxvpr/RedmondAreaDescriptionofScenarioB.pdf",
    "https://resources.finalsite.net/images/v1796406223/lwsdorg/kotz8budzxhahx97hazx/RedmondAreaDescriptionofScenarioC.pdf",
]

OVERPASS = "https://overpass-api.de/api/interpreter"
BBOX = "47.55,-122.30,47.80,-121.95"
OSM_QUERIES = {
    "schools.json": f'[out:json][timeout:60];(nwr["amenity"="school"]({BBOX}););out center tags;',
    "roads.json": (
        "[out:json][timeout:180];way[\"highway\"~\"^(motorway|trunk|primary|secondary|tertiary|unclassified|"
        f"residential|motorway_link|trunk_link|primary_link|secondary_link|tertiary_link)$\"]({BBOX});out geom;"
    ),
}


def download(url, dest, **kw):
    if os.path.exists(dest):
        print("have", os.path.relpath(dest, ROOT))
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    r = requests.post(url, headers=UA, timeout=300, **kw) if "data" in kw else requests.get(url, headers=UA, timeout=120)
    r.raise_for_status()
    with open(dest, "wb") as f:
        f.write(r.content)
    print("got ", os.path.relpath(dest, ROOT), len(r.content))


def main():
    for url in PDF_URLS:
        download(url, os.path.join(ROOT, "data", "pdfs", url.rsplit("/", 1)[1]))
    for url in DESCRIPTION_URLS:
        download(url, os.path.join(ROOT, "data", "pdfs", "descriptions", url.rsplit("/", 1)[1]))
    for name, query in OSM_QUERIES.items():
        download(OVERPASS, os.path.join(ROOT, "data", "osm", name), data={"data": query})


if __name__ == "__main__":
    main()
