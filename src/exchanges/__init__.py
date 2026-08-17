from src.exchanges.binance import BinanceCollector
from src.exchanges.gate import GateCollector
from src.exchanges.kucoin import KucoinCollector
from src.exchanges.mexc import MexcCollector
from src.exchanges.okx import OkxCollector

COLLECTORS = {
    "mexc": MexcCollector,
    "kucoin": KucoinCollector,
    "gate": GateCollector,
    "okx": OkxCollector,
    "binance": BinanceCollector,
}
