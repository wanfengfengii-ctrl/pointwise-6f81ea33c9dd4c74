"""Replay the ordinary two-beat broadcast through the original HTTP services."""
import json
from tempfile import TemporaryDirectory

from tests.support import BroadcastSite


def require(actual, expected, label):
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def observe(directory, hold_mode, preset):
    site = BroadcastSite(directory)
    try:
        show = site.show(first_beat=1, last_beat=2, default_preset=60, limit=20)
        held = site.gate.hold("/internal/action", hold_mode, show_id=show, request_id="S")
        first = site.act(show, "A", 1, "S", status=202)
        receipt_hold = site.gate.hold("/internal/receipt", "request", show_id=show, request_id="S")
        require(site.receipt(show, "speech", "S", 202)["status"], "pending", "outstanding speech")
        tune = site.gain(show, 2, preset, "G")
        released = held.release()
        require(len(released), 1, "held actions")
        status, result = released[0]
        require((status, result["outcome"]), (200, "sent"), "actual speech action")
        receipt_hold.release()
        receipt = site.receipt(show, "speech", "S")
        require(receipt["outcome"], "sent", "original speech outcome")
        played = [site.advance(show, beat, f"bg{beat}")["gain"] for beat in (1, 2)]
        require(played, [20, preset], "played gains")
        seal = site.seal(show)
        book = site.book(seal["book_id"])
        reference_beats = [
            row["beat"] for row in book["beats"]
            if row["gain"] == 60 and all(fact["outcome"] == "silent" for fact in row["speech"])
        ]
        require(reference_beats, [2] if preset == 60 else [], "observed quiet reference beats")
        site.restart()
        require(site.act(show, "A", 1, "S"), receipt, "speech replay")
        require(site.gain(show, 2, preset, "G"), tune, "gain replay")
        require(site.seal(show), seal, "seal replay")
        require(site.book(seal["book_id"]), book, "book after restart")
        return {
            "hold": hold_mode, "first_speech": first["status"], "gain_receipt": tune,
            "played_gains": played, "observed_reference_beats": reference_beats,
        }
    finally:
        site.close()


def main():
    for mode, preset in (("response", 45), ("request", 45), ("request", 60)):
        with TemporaryDirectory(prefix="quiet-pair-example-") as directory:
            print(json.dumps(observe(directory, mode, preset), ensure_ascii=False))


if __name__ == "__main__":
    main()
