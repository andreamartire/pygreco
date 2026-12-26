'''
Created on 14/apr/2015

@author: Andrea Martire
'''

import copy
import time

import Constants
import Utils
from model.Generator import Generator

MATE_SCORE = 30000
INF = 100000

PIECE_VALUES = {
    Constants.PAWN_CODE: 100,
    Constants.KNIGHT_CODE: 320,
    Constants.BITSHOP_CODE: 330,
    Constants.ROOK_CODE: 500,
    Constants.QUEEN_CODE: 900,
    Constants.KING_CODE: 20000,
}

# Piece-square tables indexed by board cell 0 (A1) .. 63 (H8) from White's perspective.
# For Black, mirror vertically with idx ^ 56.
PAWN_PST = (
     0,  0,  0,  0,  0,  0,  0,  0,
     5, 10, 10,-20,-20, 10, 10,  5,
     5, -5,-10,  0,  0,-10, -5,  5,
     0,  0,  0, 20, 20,  0,  0,  0,
     5,  5, 10, 25, 25, 10,  5,  5,
    10, 10, 20, 30, 30, 20, 10, 10,
    50, 50, 50, 50, 50, 50, 50, 50,
     0,  0,  0,  0,  0,  0,  0,  0,
)

KNIGHT_PST = (
   -50,-40,-30,-30,-30,-30,-40,-50,
   -40,-20,  0,  5,  5,  0,-20,-40,
   -30,  5, 10, 15, 15, 10,  5,-30,
   -30,  0, 15, 20, 20, 15,  0,-30,
   -30,  5, 15, 20, 20, 15,  5,-30,
   -30,  0, 10, 15, 15, 10,  0,-30,
   -40,-20,  0,  0,  0,  0,-20,-40,
   -50,-40,-30,-30,-30,-30,-40,-50,
)

BISHOP_PST = (
   -20,-10,-10,-10,-10,-10,-10,-20,
   -10,  5,  0,  0,  0,  0,  5,-10,
   -10, 10, 10, 10, 10, 10, 10,-10,
   -10,  0, 10, 10, 10, 10,  0,-10,
   -10,  5,  5, 10, 10,  5,  5,-10,
   -10,  0,  5, 10, 10,  5,  0,-10,
   -10,  0,  0,  0,  0,  0,  0,-10,
   -20,-10,-10,-10,-10,-10,-10,-20,
)

ROOK_PST = (
     0,  0,  5, 10, 10,  5,  0,  0,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
     5, 10, 10, 10, 10, 10, 10,  5,
     0,  0,  0,  0,  0,  0,  0,  0,
)

QUEEN_PST = (
   -20,-10,-10, -5, -5,-10,-10,-20,
   -10,  0,  5,  0,  0,  0,  0,-10,
   -10,  5,  5,  5,  5,  5,  0,-10,
     0,  0,  5,  5,  5,  5,  0, -5,
    -5,  0,  5,  5,  5,  5,  0, -5,
   -10,  0,  5,  5,  5,  5,  0,-10,
   -10,  0,  0,  0,  0,  0,  0,-10,
   -20,-10,-10, -5, -5,-10,-10,-20,
)

KING_PST = (
    20, 30, 10,  0,  0, 10, 30, 20,
    20, 20,  0,  0,  0,  0, 20, 20,
   -10,-20,-20,-20,-20,-20,-20,-10,
   -20,-30,-30,-40,-40,-30,-30,-20,
   -30,-40,-40,-50,-50,-40,-40,-30,
   -30,-40,-40,-50,-50,-40,-40,-30,
   -30,-40,-40,-50,-50,-40,-40,-30,
   -30,-40,-40,-50,-50,-40,-40,-30,
)


class _SearchTimeout(Exception):
    pass


class AlphaBeta(object):
    nodes = 0
    last_score = 0
    last_pv = []
    _deadline = None

    @staticmethod
    def _orderMoves(moves, pvMove=None):
        def key(m):
            if pvMove is not None and m.start == pvMove.start and m.end == pvMove.end and m.type == pvMove.type:
                return -10000
            if m.type in (
                Constants.MOVE_QUEEN_PROMO_CAPTURE,
                Constants.MOVE_ROOK_PROMO_CAPTURE,
                Constants.MOVE_BITSHOP_PROMO_CAPTURE,
                Constants.MOVE_KNIGHT_PROMO_CAPTURE,
            ):
                return -9000 - PIECE_VALUES.get(m.pieceEnd, 0)
            if m.type in (
                Constants.MOVE_QUEEN_PROMOTION,
                Constants.MOVE_ROOK_PROMOTION,
                Constants.MOVE_BITSHOP_PROMOTION,
                Constants.MOVE_KNIGHT_PROMOTION,
            ):
                return -8000
            if m.type == Constants.MOVE_CAPTURE or m.type == Constants.MOVE_EP_CAPTURE:
                victim = PIECE_VALUES.get(m.pieceEnd, 100)
                attacker = PIECE_VALUES.get(m.pieceStart, 100)
                return -5000 - (victim * 10 - attacker)
            if m.type in (Constants.MOVE_KING_CASTLE, Constants.MOVE_QUEEN_CASTLE):
                return -100
            return 0

        return sorted(moves, key=key)

    @staticmethod
    def _negamax(board, currPlayer, depth, ply, alpha, beta):
        if AlphaBeta._deadline is not None and (AlphaBeta.nodes & 255) == 0:
            if time.monotonic() >= AlphaBeta._deadline:
                raise _SearchTimeout()

        AlphaBeta.nodes += 1

        if depth <= 0:
            return AlphaBeta.utility(board, currPlayer), []

        moves = Generator.getAllLegalMoves(board, currPlayer, True)
        if not moves:
            if Generator.isKingInCheck(board, currPlayer):
                return -MATE_SCORE + ply, []
            return 0, []

        moves = AlphaBeta._orderMoves(moves)
        bestScore = -INF
        bestPv = []
        opponent = Utils.toggle(currPlayer)

        for move in moves:
            board.executeMove(move)
            try:
                childScore, childPv = AlphaBeta._negamax(board, opponent, depth - 1, ply + 1, -beta, -alpha)
            finally:
                board.rollbackLastMove()
            score = -childScore

            if score > bestScore:
                bestScore = score
                bestPv = [copy.copy(move)] + childPv

            if score > alpha:
                alpha = score
            if alpha >= beta:
                break

        return bestScore, bestPv

    @staticmethod
    def calculateSolution(board, currPlayer, deep=3, time_limit=None, post_callback=None):
        AlphaBeta.nodes = 0
        AlphaBeta.last_score = 0
        AlphaBeta.last_pv = []
        startTime = time.monotonic()
        AlphaBeta._deadline = (startTime + time_limit) if time_limit is not None else None

        rootMoves = Generator.getAllLegalMoves(board, currPlayer, True)
        if not rootMoves:
            AlphaBeta._deadline = None
            return None

        if len(rootMoves) == 1:
            onlyMove = copy.copy(rootMoves[0])
            AlphaBeta.last_pv = [onlyMove]
            AlphaBeta.nodes = 1
            AlphaBeta._deadline = None
            return onlyMove

        bestMove = copy.copy(rootMoves[0])
        bestScore = -INF
        bestPv = [bestMove]
        opponent = Utils.toggle(currPlayer)
        maxDepth = max(1, deep)

        try:
            for depth in range(1, maxDepth + 1):
                orderedMoves = AlphaBeta._orderMoves(rootMoves, bestMove)
                alpha = -INF
                beta = INF
                iterBestMove = None
                iterBestScore = -INF
                iterBestPv = []

                for move in orderedMoves:
                    board.executeMove(move)
                    try:
                        childScore, childPv = AlphaBeta._negamax(board, opponent, depth - 1, 1, -beta, -alpha)
                    finally:
                        board.rollbackLastMove()
                    score = -childScore

                    if score > iterBestScore:
                        iterBestScore = score
                        iterBestMove = copy.copy(move)
                        iterBestPv = [iterBestMove] + childPv

                    if score > alpha:
                        alpha = score

                if iterBestMove is not None:
                    bestMove = iterBestMove
                    bestScore = iterBestScore
                    bestPv = iterBestPv
                    AlphaBeta.last_score = bestScore
                    AlphaBeta.last_pv = bestPv

                    if post_callback is not None:
                        elapsedCs = int((time.monotonic() - startTime) * 100)
                        post_callback(depth, bestScore, elapsedCs, AlphaBeta.nodes, bestPv)

                    if abs(bestScore) >= MATE_SCORE - 100:
                        break
        except _SearchTimeout:
            pass
        finally:
            AlphaBeta._deadline = None

        return bestMove

    @staticmethod
    def maxValue(board, currPlayer, deep, alpha, beta):
        score, _ = AlphaBeta._negamax(board, currPlayer, deep, 0, alpha, beta)
        return score

    @staticmethod
    def minValue(board, currPlayer, deep, alpha, beta):
        score, _ = AlphaBeta._negamax(board, currPlayer, deep, 0, -beta, -alpha)
        return -score

    @staticmethod
    def utility(board, currPlayer):
        pos = Utils.getPositionByCellBitArray
        whiteScore = 0
        for bb in board.whitePawnsIndexes:
            whiteScore += 100 + PAWN_PST[pos(bb)]
        for bb in board.whiteKnightIndexes:
            whiteScore += 320 + KNIGHT_PST[pos(bb)]
        for bb in board.whiteBitshopsIndexes:
            whiteScore += 330 + BISHOP_PST[pos(bb)]
        for bb in board.whiteRooksIndexes:
            whiteScore += 500 + ROOK_PST[pos(bb)]
        for bb in board.whiteQueenIndexes:
            whiteScore += 900 + QUEEN_PST[pos(bb)]
        for bb in board.whiteKingIndex:
            whiteScore += 20000 + KING_PST[pos(bb)]

        blackScore = 0
        for bb in board.blackPawnsIndexes:
            blackScore += 100 + PAWN_PST[pos(bb) ^ 56]
        for bb in board.blackKnightIndexes:
            blackScore += 320 + KNIGHT_PST[pos(bb) ^ 56]
        for bb in board.blackBitshopsIndexes:
            blackScore += 330 + BISHOP_PST[pos(bb) ^ 56]
        for bb in board.blackRooksIndexes:
            blackScore += 500 + ROOK_PST[pos(bb) ^ 56]
        for bb in board.blackQueenIndexes:
            blackScore += 900 + QUEEN_PST[pos(bb) ^ 56]
        for bb in board.blackKingIndex:
            blackScore += 20000 + KING_PST[pos(bb) ^ 56]

        diff = whiteScore - blackScore
        return diff if currPlayer == Constants.WHITE else -diff
