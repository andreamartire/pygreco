'''
WinBoard / XBoard (CECP v2) protocol adapter for PyGreco.

Supports both WinBoard-compatible GUIs (WinBoard, XBoard, Arena, CuteChess)
and direct interactive play from the terminal.
'''

import os
import re
import sys

# Ensure src/ is importable even when invoked as `python src/WinBoard.py`
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import Constants
import Utils
from engine.AlphaBeta import AlphaBeta
from model import EnPassant, Move, MoveCache, QuadBitBoard
from model.Generator import Generator

COORD_MOVE_RE = re.compile(r'^([a-h][1-8])([a-h][1-8])([qrbnQRBN])?$')

PROMO_TO_CHAR = {
    Constants.MOVE_QUEEN_PROMOTION: 'q',
    Constants.MOVE_QUEEN_PROMO_CAPTURE: 'q',
    Constants.MOVE_ROOK_PROMOTION: 'r',
    Constants.MOVE_ROOK_PROMO_CAPTURE: 'r',
    Constants.MOVE_BITSHOP_PROMOTION: 'b',
    Constants.MOVE_BITSHOP_PROMO_CAPTURE: 'b',
    Constants.MOVE_KNIGHT_PROMOTION: 'n',
    Constants.MOVE_KNIGHT_PROMO_CAPTURE: 'n',
}

CHAR_TO_PROMO_TYPES = {
    'q': (Constants.MOVE_QUEEN_PROMOTION, Constants.MOVE_QUEEN_PROMO_CAPTURE),
    'r': (Constants.MOVE_ROOK_PROMOTION, Constants.MOVE_ROOK_PROMO_CAPTURE),
    'b': (Constants.MOVE_BITSHOP_PROMOTION, Constants.MOVE_BITSHOP_PROMO_CAPTURE),
    'n': (Constants.MOVE_KNIGHT_PROMOTION, Constants.MOVE_KNIGHT_PROMO_CAPTURE),
}


def cell_name(idx):
    return chr(ord('a') + (idx % 8)) + str((idx // 8) + 1)


def move_to_coord(move):
    start_idx = Utils.getPositionByCellBitArray(move.start)
    end_idx = Utils.getPositionByCellBitArray(move.end)
    promo = PROMO_TO_CHAR.get(int(move.type), '')
    return cell_name(start_idx) + cell_name(end_idx) + promo


def parse_move(board, color, text):
    token = text.strip()
    legal_moves = Generator.getAllLegalMoves(board, color, True)

    if token in ('O-O', 'o-o', '0-0'):
        for m in legal_moves:
            if m.type == Constants.MOVE_KING_CASTLE:
                return m
        return None

    if token in ('O-O-O', 'o-o-o', '0-0-0'):
        for m in legal_moves:
            if m.type == Constants.MOVE_QUEEN_CASTLE:
                return m
        return None

    match = COORD_MOVE_RE.match(token)
    if not match:
        return None

    start_name, end_name, promo_char = match.groups()
    start_idx = Utils.cellIndexByCellName(start_name)
    end_idx = Utils.cellIndexByCellName(end_name)
    if start_idx is None or end_idx is None:
        return None

    start_bb = Utils.getCellBitArrayById(start_idx)
    end_bb = Utils.getCellBitArrayById(end_idx)
    promo_lower = promo_char.lower() if promo_char else None

    for m in legal_moves:
        if m.start == start_bb and m.end == end_bb:
            m_type = int(m.type)
            if m_type in PROMO_TO_CHAR:
                if promo_lower is None:
                    # Default to queen if user omitted promotion letter
                    if m_type in CHAR_TO_PROMO_TYPES['q']:
                        return m
                elif m_type in CHAR_TO_PROMO_TYPES.get(promo_lower, ()):
                    return m
            else:
                if promo_lower is None:
                    return m

    return None


def setboard_from_fen(board, fen):
    parts = fen.strip().split()
    if len(parts) < 4:
        raise ValueError("Invalid FEN: expected at least 4 fields")

    placement, active, castling, ep = parts[0], parts[1], parts[2], parts[3]
    halfmove = int(parts[4]) if len(parts) >= 5 and parts[4].isdigit() else 0

    ranks = placement.split('/')
    if len(ranks) != 8:
        raise ValueError("Invalid FEN: expected 8 ranks")

    board.clean()
    board.moveHistory = []
    board.moveSize = 0
    board.moveCounterExecution = 0
    board.moveCounterRollback = 0
    board.whiteKingCastleRight = 0
    board.whiteQueenCastleRight = 0
    board.blackKingCastleRight = 0
    board.blackQueenCastleRight = 0
    board.doublePushColumn = EnPassant.noDoublePushColumn

    valid_pieces = set('pnbrqkPNBRQK')
    for fen_rank_idx, rank_str in enumerate(ranks):
        rank = 7 - fen_rank_idx
        file_idx = 0
        for ch in rank_str:
            if ch.isdigit():
                file_idx += int(ch)
            elif ch in valid_pieces:
                if file_idx > 7:
                    raise ValueError("Invalid FEN: rank overflow")
                board.setCellbyId(rank * 8 + file_idx, ch)
                file_idx += 1
            else:
                raise ValueError("Invalid FEN piece: " + ch)
        if file_idx != 8:
            raise ValueError("Invalid FEN: rank incomplete")

    if active == 'w':
        board.sideToMove = Constants.WHITE
    elif active == 'b':
        board.sideToMove = Constants.BLACK
    else:
        raise ValueError("Invalid FEN active color: " + active)

    if 'K' in castling:
        board.whiteKingCastleRight = 1
    if 'Q' in castling:
        board.whiteQueenCastleRight = 1
    if 'k' in castling:
        board.blackKingCastleRight = 1
    if 'q' in castling:
        board.blackQueenCastleRight = 1

    min_move_size = 0
    if ep != '-':
        if len(ep) != 2 or ep[0].lower() not in 'abcdefgh' or ep[1] not in '36':
            raise ValueError("Invalid FEN en passant square: " + ep)
        ep_col = ord(ep[0].lower()) - ord('a')
        ep_row = int(ep[1])
        if ep_row == 6 and board.sideToMove == Constants.WHITE:
            start_idx = 6 * 8 + ep_col
            end_idx = 4 * 8 + ep_col
        elif ep_row == 3 and board.sideToMove == Constants.BLACK:
            start_idx = 1 * 8 + ep_col
            end_idx = 3 * 8 + ep_col
        else:
            raise ValueError("Invalid FEN en passant square for side to move: " + ep)

        start_bb = Utils.getCellBitArrayById(start_idx)
        end_bb = Utils.getCellBitArrayById(end_idx)
        board.moveHistory.append(
            Move.Move(start_bb, end_bb, Constants.PAWN_CODE, Constants.MOVE_DOUBLE_PAWN)
        )
        board.moveSize = 1
        board.doublePushColumn = EnPassant.columnByStartPosition[start_bb]
        min_move_size = 1

    if len(board.whiteKingIndex) != 1 or len(board.blackKingIndex) != 1:
        raise ValueError("Invalid FEN: each side must have exactly one king")

    MoveCache.MoveCache.clear()
    return halfmove, min_move_size


def is_insufficient_material(board):
    if (
        board.whitePawnsIndexes
        or board.blackPawnsIndexes
        or board.whiteRooksIndexes
        or board.blackRooksIndexes
        or board.whiteQueenIndexes
        or board.blackQueenIndexes
    ):
        return False
    white_minors = len(board.whiteKnightIndexes) + len(board.whiteBitshopsIndexes)
    black_minors = len(board.blackKnightIndexes) + len(board.blackBitshopsIndexes)
    return white_minors <= 1 and black_minors <= 1


class WinBoardEngine(object):
    def __init__(self, out=None):
        self.out = out if out is not None else sys.stdout
        self.board = QuadBitBoard.QuadBitBoard()
        self.force_mode = False
        self.engine_color = Constants.BLACK
        self.max_depth = 3
        self.fixed_time = None
        self.engine_time_cs = None
        self.opponent_time_cs = None
        self.post = False
        self.game_over = False
        self.halfmove_clock = 0
        self.min_move_size = 0
        self.position_counts = {}
        self.state_stack = []
        self._record_position()

    def _send(self, line):
        self.out.write(line + '\n')
        self.out.flush()

    def _pos_key(self):
        return (self.board.getHash(), self.board.sideToMove)

    def _record_position(self):
        key = self._pos_key()
        self.position_counts[key] = self.position_counts.get(key, 0) + 1

    def _unrecord_position(self):
        key = self._pos_key()
        count = self.position_counts.get(key, 0)
        if count <= 1:
            self.position_counts.pop(key, None)
        else:
            self.position_counts[key] = count - 1

    def _apply_move(self, move):
        self.state_stack.append(self.halfmove_clock)
        is_reset = (
            move.pieceStart == Constants.PAWN_CODE
            or move.type in (
                Constants.MOVE_CAPTURE,
                Constants.MOVE_EP_CAPTURE,
                Constants.MOVE_QUEEN_PROMO_CAPTURE,
                Constants.MOVE_ROOK_PROMO_CAPTURE,
                Constants.MOVE_BITSHOP_PROMO_CAPTURE,
                Constants.MOVE_KNIGHT_PROMO_CAPTURE,
            )
        )
        self.board.executeMove(move)
        self.halfmove_clock = 0 if is_reset else self.halfmove_clock + 1
        self._record_position()

    def _undo_one(self):
        if self.board.moveSize <= self.min_move_size:
            return False
        self._unrecord_position()
        self.board.rollbackLastMove()
        if self.state_stack:
            self.halfmove_clock = self.state_stack.pop()
        self.game_over = False
        return True

    def _check_game_result(self):
        legal_moves = Generator.getAllLegalMoves(self.board, self.board.sideToMove, True)
        if not legal_moves:
            if Generator.isKingInCheck(self.board, self.board.sideToMove):
                if self.board.sideToMove == Constants.WHITE:
                    return '0-1 {Black mates}'
                return '1-0 {White mates}'
            return '1/2-1/2 {Stalemate}'

        if is_insufficient_material(self.board):
            return '1/2-1/2 {Insufficient material}'

        if self.position_counts.get(self._pos_key(), 0) >= 3:
            return '1/2-1/2 {Draw by repetition}'

        if self.halfmove_clock >= 100:
            return '1/2-1/2 {Draw by fifty move rule}'

        return None

    def _reset_game(self):
        MoveCache.MoveCache.clear()
        self.board = QuadBitBoard.QuadBitBoard()
        self.force_mode = False
        self.engine_color = Constants.BLACK
        self.game_over = False
        self.halfmove_clock = 0
        self.min_move_size = 0
        self.position_counts = {}
        self.state_stack = []
        self._record_position()

    def _compute_time_budget(self):
        if self.fixed_time is not None:
            return max(0.1, self.fixed_time)
        if self.engine_time_cs is not None:
            remaining_sec = max(0.1, self.engine_time_cs / 100.0)
            return max(0.1, min(5.0, remaining_sec / 30.0))
        return None

    def _post_callback(self, depth, score, elapsed_cs, nodes, pv):
        if self.post:
            pv_str = ' '.join(move_to_coord(m) for m in pv)
            self._send('%d %d %d %d %s' % (depth, score, elapsed_cs, nodes, pv_str))

    def _play_engine_move(self):
        if self.game_over:
            return

        result = self._check_game_result()
        if result is not None:
            self.game_over = True
            self._send(result)
            return

        time_limit = self._compute_time_budget()
        # With an explicit clock budget, allow deeper iterative deepening.
        search_depth = max(self.max_depth, 6) if self.fixed_time is not None else self.max_depth

        move = AlphaBeta.calculateSolution(
            self.board,
            self.board.sideToMove,
            deep=search_depth,
            time_limit=time_limit,
            post_callback=self._post_callback if self.post else None,
        )
        if move is None:
            result = self._check_game_result()
            if result is not None:
                self.game_over = True
                self._send(result)
            return

        coord = move_to_coord(move)
        self._apply_move(move)
        self._send('move ' + coord)

        result = self._check_game_result()
        if result is not None:
            self.game_over = True
            self._send(result)

    def _handle_user_move(self, move_text):
        move = parse_move(self.board, self.board.sideToMove, move_text)
        if move is None:
            self._send('Illegal move: ' + move_text)
            return

        self._apply_move(move)
        result = self._check_game_result()
        if result is not None:
            self.game_over = True
            self._send(result)
            return

        if not self.force_mode and self.board.sideToMove == self.engine_color:
            self._play_engine_move()

    def _render_ascii_board(self):
        lines = []
        piece_map = {
            (Constants.WHITE, Constants.PAWN_CODE): 'P',
            (Constants.WHITE, Constants.KNIGHT_CODE): 'N',
            (Constants.WHITE, Constants.BITSHOP_CODE): 'B',
            (Constants.WHITE, Constants.ROOK_CODE): 'R',
            (Constants.WHITE, Constants.QUEEN_CODE): 'Q',
            (Constants.WHITE, Constants.KING_CODE): 'K',
            (Constants.BLACK, Constants.PAWN_CODE): 'p',
            (Constants.BLACK, Constants.KNIGHT_CODE): 'n',
            (Constants.BLACK, Constants.BITSHOP_CODE): 'b',
            (Constants.BLACK, Constants.ROOK_CODE): 'r',
            (Constants.BLACK, Constants.QUEEN_CODE): 'q',
            (Constants.BLACK, Constants.KING_CODE): 'k',
        }
        lines.append('  +---+---+---+---+---+---+---+---+')
        for rank in range(7, -1, -1):
            row = [str(rank + 1) + ' |']
            for file_idx in range(8):
                bb = Utils.getCellBitArrayById(rank * 8 + file_idx)
                code = self.board.getPieceCode(bb)
                if code == Constants.NO_PIECE_CODE:
                    ch = ' '
                else:
                    color = Constants.BLACK if (self.board.black & bb) else Constants.WHITE
                    ch = piece_map.get((color, code), '?')
                row.append(' ' + ch + ' |')
            lines.append(''.join(row))
            lines.append('  +---+---+---+---+---+---+---+---+')
        lines.append('    a   b   c   d   e   f   g   h')
        side = 'WHITE' if self.board.sideToMove == Constants.WHITE else 'BLACK'
        lines.append('Side to move: ' + side)
        return '\n'.join(lines)

    def handle_command(self, raw_line):
        line = raw_line.strip()
        if not line:
            return True

        parts = line.split()
        cmd = parts[0]
        args = parts[1:]

        if cmd == 'quit':
            return False

        if cmd == 'xboard':
            return True

        if cmd == 'protover':
            proto = int(args[0]) if args and args[0].isdigit() else 1
            if proto >= 2:
                self._send(
                    'feature myname="PyGreco" sigint=0 sigterm=0 reuse=1 '
                    'setboard=1 ping=1 usermove=1 colors=0 analyze=0 draw=0 '
                    'variants="normal" done=1'
                )
            return True

        if cmd in ('accepted', 'rejected', 'random', 'computer', 'easy', 'hard',
                   'nopost', 'name', 'rating', 'ics', 'hint', 'bk', 'draw', '?'):
            if cmd == 'nopost':
                self.post = False
            return True

        if cmd == 'post':
            self.post = True
            return True

        if cmd == 'ping':
            if args:
                self._send('pong ' + args[0])
            return True

        if cmd == 'new':
            self._reset_game()
            return True

        if cmd == 'force':
            self.force_mode = True
            return True

        if cmd == 'go':
            self.force_mode = False
            self.engine_color = self.board.sideToMove
            self._play_engine_move()
            return True

        if cmd == 'playother':
            self.force_mode = False
            self.engine_color = Utils.toggle(self.board.sideToMove)
            return True

        if cmd == 'white':
            self.board.sideToMove = Constants.WHITE
            self.engine_color = Constants.BLACK
            return True

        if cmd == 'black':
            self.board.sideToMove = Constants.BLACK
            self.engine_color = Constants.WHITE
            return True

        if cmd == 'setboard':
            fen = ' '.join(args)
            try:
                halfmove, min_size = setboard_from_fen(self.board, fen)
                self.halfmove_clock = halfmove
                self.min_move_size = min_size
                self.position_counts = {}
                self.state_stack = []
                self.game_over = False
                self._record_position()
            except ValueError as exc:
                self._send('tellusererror Illegal position: ' + str(exc))
            return True

        if cmd == 'level':
            return True

        if cmd == 'st':
            if args:
                try:
                    self.fixed_time = float(args[0])
                except ValueError:
                    pass
            return True

        if cmd == 'sd':
            if args and args[0].isdigit():
                self.max_depth = max(1, int(args[0]))
            return True

        if cmd == 'time':
            if args and args[0].lstrip('-').isdigit():
                self.engine_time_cs = int(args[0])
            return True

        if cmd == 'otim':
            if args and args[0].lstrip('-').isdigit():
                self.opponent_time_cs = int(args[0])
            return True

        if cmd == 'undo':
            self._undo_one()
            return True

        if cmd == 'remove':
            self._undo_one()
            self._undo_one()
            return True

        if cmd == 'result':
            self.game_over = True
            return True

        if cmd == 'usermove':
            if args:
                self._handle_user_move(args[0])
            return True

        # Helpful terminal-only commands for human play
        if cmd in ('show', 'board'):
            self._send(self._render_ascii_board())
            return True

        if cmd == 'moves':
            legal = Generator.getAllLegalMoves(self.board, self.board.sideToMove, True)
            self._send(' '.join(sorted(move_to_coord(m) for m in legal)))
            return True

        if cmd == 'help':
            self._send(
                'Commands: e2e4 (or usermove e2e4), go, new, force, undo, remove, '
                'sd <depth>, st <sec>, setboard <FEN>, post, nopost, show, moves, quit'
            )
            return True

        # Fallback: allow bare coordinate moves (e.g. e2e4, e7e8q, O-O)
        if COORD_MOVE_RE.match(cmd) or cmd in ('O-O', 'o-o', '0-0', 'O-O-O', 'o-o-o', '0-0-0'):
            self._handle_user_move(cmd)
            return True

        self._send('Error (unknown command): ' + cmd)
        return True

    def run(self, inp=None):
        stream = inp if inp is not None else sys.stdin
        for line in stream:
            if not self.handle_command(line):
                break


def main():
    engine = WinBoardEngine()
    engine.run()


if __name__ == '__main__':
    main()
