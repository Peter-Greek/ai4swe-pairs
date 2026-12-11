"""python-chess side of the perft check (claude4 session); runs in tmp/chess-check-venv (chess 1.11.2)."""
import json
import sys

import chess


def stats(board, depth, out):
    if depth == 1:
        for move in board.legal_moves:
            out[0] += 1
            out[1] += board.is_capture(move)
            out[2] += board.is_en_passant(move)
            out[3] += board.is_castling(move)
            out[4] += move.promotion is not None
            board.push(move)
            if board.is_check():
                out[5] += 1
                out[6] += not any(True for _ in board.legal_moves)
            board.pop()
        return
    for move in list(board.legal_moves):
        board.push(move)
        stats(board, depth - 1, out)
        board.pop()


def main():
    cases = json.load(open(sys.argv[1], encoding="utf-8"))
    result = []
    for c in cases:
        board = chess.Board(c["fen"])
        out = [0] * 7
        if c["depth"] == 0:
            out[0] = 1
        else:
            stats(board, c["depth"], out)
        result.append({"id": c["id"], "value": dict(zip(("nodes", "captures", "en_passant", "castles", "promotions",
                                                         "checks", "checkmates"), out, strict=True))})
    json.dump(result, open(sys.argv[2], "w", encoding="utf-8"))


if __name__ == "__main__":
    main()
