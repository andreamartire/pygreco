'''
Local Web GUI server that talks to PyGreco through the WinBoard (CECP v2) protocol.
'''

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import Constants
import Utils
from WinBoard import (
    WinBoardEngine,
    is_insufficient_material,
    move_to_coord,
    parse_move,
    setboard_from_fen,
)
from model import QuadBitBoard
from model.Generator import Generator

PIECE_TO_CHAR = {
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


def board_to_dict(board):
    squares = {}
    for idx in range(64):
        bb = Utils.getCellBitArrayById(idx)
        code = board.getPieceCode(bb)
        if code != Constants.NO_PIECE_CODE:
            color = Constants.BLACK if (board.black & bb) else Constants.WHITE
            name = chr(ord('a') + (idx % 8)) + str((idx // 8) + 1)
            squares[name] = PIECE_TO_CHAR[(color, code)]
    return squares


def legal_moves_map(board):
    moves = Generator.getAllLegalMoves(board, board.sideToMove, True)
    result = {}
    for m in moves:
        coord = move_to_coord(m)
        src = coord[:2]
        result.setdefault(src, []).append(coord)
    return result


class _LineCollector(object):
    def __init__(self):
        self.lines = []
        self._buf = ''

    def write(self, data):
        self._buf += data
        while '\n' in self._buf:
            line, self._buf = self._buf.split('\n', 1)
            line = line.rstrip('\r')
            if line:
                self.lines.append(line)

    def flush(self):
        pass

    def take_lines(self):
        out = self.lines
        self.lines = []
        return out


class WinBoardSession(object):
    def __init__(self):
        self.lock = threading.Lock()
        self.collector = _LineCollector()
        self.engine = WinBoardEngine(out=self.collector)
        self.board = QuadBitBoard.QuadBitBoard()
        self.depth = 3
        self.player_color = 'white'
        self.moves_history = []
        self.last_move = None
        self.result_text = None
        self.thinking = []
        self.protocol_log = []
        self.min_move_size = 0

        self._exec_cmd('xboard')
        self._exec_cmd('protover 2')
        self._sync_new('white', 3)

    def _log(self, direction, text):
        self.protocol_log.append(direction + ' ' + text)
        if len(self.protocol_log) > 80:
            self.protocol_log = self.protocol_log[-80:]

    def _exec_cmd(self, cmd):
        self._log('>', cmd)
        self.engine.handle_command(cmd)
        lines = self.collector.take_lines()
        for line in lines:
            self._log('<', line)
        return lines

    def _parse_engine_lines(self, lines):
        engine_move = None
        illegal = None
        result = None
        thinking = []
        for line in lines:
            if line.startswith('move '):
                engine_move = line[5:].strip()
            elif line.startswith('Illegal move:'):
                illegal = line
            elif line.startswith(('1-0 ', '0-1 ', '1/2-1/2 ')):
                result = line
            elif line and line[0].isdigit():
                parts = line.split()
                if len(parts) >= 5:
                    try:
                        thinking.append({
                            'depth': int(parts[0]),
                            'score_cp': int(parts[1]),
                            'time_cs': int(parts[2]),
                            'nodes': int(parts[3]),
                            'pv': ' '.join(parts[4:]),
                        })
                    except ValueError:
                        pass
        return engine_move, illegal, result, thinking

    def _apply_mirror(self, move_text):
        m = parse_move(self.board, self.board.sideToMove, move_text)
        if m is not None:
            self.board.executeMove(m)
            coord = move_to_coord(m)
            self.moves_history.append(coord)
            self.last_move = [coord[:2], coord[2:4]]
            return True
        return False

    def _sync_new(self, color, depth):
        self.player_color = 'black' if color == 'black' else 'white'
        self.depth = max(1, min(5, int(depth)))
        self.board = QuadBitBoard.QuadBitBoard()
        self.moves_history = []
        self.last_move = None
        self.result_text = None
        self.thinking = []
        self.min_move_size = 0

        self._exec_cmd('new')
        self._exec_cmd('sd ' + str(self.depth))
        self._exec_cmd('post')

        if self.player_color == 'black':
            lines = self._exec_cmd('go')
            engine_move, _, result, thinking = self._parse_engine_lines(lines)
            if thinking:
                self.thinking = thinking
            if engine_move:
                self._apply_mirror(engine_move)
            if result:
                self.result_text = result

    def state(self):
        in_check = Generator.isKingInCheck(self.board, self.board.sideToMove)
        king_sq = None
        if in_check:
            k_dict = (
                self.board.whiteKingIndex
                if self.board.sideToMove == Constants.WHITE
                else self.board.blackKingIndex
            )
            if k_dict:
                idx = Utils.getPositionByCellBitArray(next(iter(k_dict)))
                king_sq = chr(ord('a') + (idx % 8)) + str((idx // 8) + 1)
        return {
            'board': board_to_dict(self.board),
            'sideToMove': 'white' if self.board.sideToMove == Constants.WHITE else 'black',
            'playerColor': self.player_color,
            'depth': self.depth,
            'legalMoves': {} if self.result_text else legal_moves_map(self.board),
            'inCheck': in_check,
            'checkSquare': king_sq,
            'lastMove': self.last_move,
            'moves': list(self.moves_history),
            'result': self.result_text,
            'thinking': list(self.thinking),
            'log': list(self.protocol_log[-24:]),
            'insufficient': is_insufficient_material(self.board),
        }

    def new_game(self, color='white', depth=None):
        with self.lock:
            self._sync_new(color, self.depth if depth is None else depth)
            return self.state()

    def set_depth(self, depth):
        with self.lock:
            self.depth = max(1, min(5, int(depth)))
            self._exec_cmd('sd ' + str(self.depth))
            return self.state()

    def play_move(self, move_text):
        with self.lock:
            if self.result_text:
                return {'error': 'Partita terminata', 'state': self.state()}
            lines = self._exec_cmd('usermove ' + move_text)
            engine_move, illegal, result, thinking = self._parse_engine_lines(lines)
            if illegal:
                return {'error': illegal, 'state': self.state()}
            self._apply_mirror(move_text)
            if thinking:
                self.thinking = thinking
            if engine_move:
                self._apply_mirror(engine_move)
            if result:
                self.result_text = result
            return {'state': self.state()}

    def undo(self):
        with self.lock:
            if len(self.moves_history) == 0:
                return self.state()
            if len(self.moves_history) == 1:
                self._exec_cmd('undo')
                self.board.rollbackLastMove()
                self.moves_history.pop()
            else:
                self._exec_cmd('remove')
                if self.board.moveSize > self.min_move_size:
                    self.board.rollbackLastMove()
                    self.moves_history.pop()
                if self.board.moveSize > self.min_move_size:
                    self.board.rollbackLastMove()
                    self.moves_history.pop()
            self.result_text = None
            self.thinking = []
            if self.moves_history:
                last = self.moves_history[-1]
                self.last_move = [last[:2], last[2:4]]
            else:
                self.last_move = None
            return self.state()

    def go(self):
        with self.lock:
            if self.result_text:
                return self.state()
            lines = self._exec_cmd('go')
            engine_move, _, result, thinking = self._parse_engine_lines(lines)
            if thinking:
                self.thinking = thinking
            if engine_move:
                self._apply_mirror(engine_move)
                self.player_color = 'white' if self.board.sideToMove == Constants.WHITE else 'black'
            if result:
                self.result_text = result
            return self.state()

    def set_fen(self, fen):
        with self.lock:
            self._exec_cmd('force')
            lines = self._exec_cmd('setboard ' + fen)
            for line in lines:
                if line.startswith('tellusererror'):
                    return {'error': line, 'state': self.state()}
            try:
                _, min_size = setboard_from_fen(self.board, fen)
                self.min_move_size = min_size
                self.moves_history = []
                self.last_move = None
                self.result_text = None
                self.thinking = []
            except ValueError as exc:
                return {'error': str(exc), 'state': self.state()}
            return {'state': self.state()}


HTML_PATH = os.path.join(_SRC_DIR, 'gui', 'index.html')
SESSION = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, payload, status=200):
        raw = json.dumps(payload).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self):
        length = int(self.headers.get('Content-Length', '0') or '0')
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode('utf-8'))

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/' or path == '/index.html':
            with open(HTML_PATH, 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == '/api/state':
            with SESSION.lock:
                self._send_json({'state': SESSION.state()})
            return
        self._send_json({'error': 'Not found'}, status=404)

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._read_json()
        if path == '/api/new':
            st = SESSION.new_game(body.get('color', 'white'), body.get('depth'))
            self._send_json({'state': st})
            return
        if path == '/api/move':
            res = SESSION.play_move(body.get('move', ''))
            self._send_json(res, status=400 if 'error' in res else 200)
            return
        if path == '/api/undo':
            self._send_json({'state': SESSION.undo()})
            return
        if path == '/api/go':
            self._send_json({'state': SESSION.go()})
            return
        if path == '/api/depth':
            self._send_json({'state': SESSION.set_depth(body.get('depth', 3))})
            return
        if path == '/api/fen':
            res = SESSION.set_fen(body.get('fen', ''))
            self._send_json(res, status=400 if 'error' in res else 200)
            return
        self._send_json({'error': 'Not found'}, status=404)


def main():
    global SESSION
    port = int(os.environ.get('PYGRECO_PORT', '8765'))
    SESSION = WinBoardSession()
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    print(f'PyGreco GUI attiva su http://127.0.0.1:{port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
