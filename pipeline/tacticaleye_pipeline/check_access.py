"""Report whether your key can see any VALORANT series. Run first."""

from .config import grid_api_key
from .grid import CENTRAL_DATA, GridClient, GridError

TITLES = "query { titles { id name } }"
SERIES = """
query ($titleId: ID!) {
  allSeries(first: 5, filter: { titleId: $titleId },
            orderBy: StartTimeScheduled, orderDirection: DESC) {
    totalCount
    edges { node { id startTimeScheduled teams { baseInfo { name } } } }
  }
}
"""


def main() -> None:
    client = GridClient(grid_api_key())
    try:
        titles = client.query(CENTRAL_DATA, TITLES)["titles"]
        print("Titles visible to this key:", ", ".join(t["name"] for t in titles))
        valorant = next((t for t in titles if "valorant" in t["name"].lower()), None)
        if not valorant:
            raise SystemExit("No VALORANT title visible to this key.")
        result = client.query(CENTRAL_DATA, SERIES, {"titleId": valorant["id"]})["allSeries"]
        print(f"VALORANT series visible: {result['totalCount']}")
        for edge in result["edges"]:
            node = edge["node"]
            names = " vs ".join(t["baseInfo"]["name"] for t in node["teams"])
            print(f"  {node['id']}  {node['startTimeScheduled']}  {names}")
    except GridError as error:
        raise SystemExit(f"GRID rejected the query: {error}")
    finally:
        client.close()


if __name__ == "__main__":
    main()
