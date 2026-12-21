"""Budget scenarios in a single currency. No provider prices are assumed."""
import argparse
from decimal import Decimal


def per_order(orders, fixed, messages, rate):
    if orders <= 0 or messages < 0 or any(not x.is_finite() or x < 0 for x in (fixed, rate)):
        raise ValueError("Expected positive orders and nonnegative finite costs and message count")
    return (fixed + messages * rate) / orders


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orders", required=True, type=int)
    parser.add_argument("--fixed", required=True, type=Decimal)
    parser.add_argument("--messages", required=True, type=int)
    parser.add_argument("--rate", required=True, type=Decimal)
    print(f"Estimated cost per order: {per_order(**vars(parser.parse_args())):.4f}")
