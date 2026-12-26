import io
import unittest

import Constants
from WinBoard import WinBoardEngine
from engine.AlphaBeta import AlphaBeta
from model import QuadBitBoard
from model.Generator import Generator


class WinBoardTest(unittest.TestCase):
    def _run_commands(self, commands):
        out = io.StringIO()
        engine = WinBoardEngine(out=out)
        for cmd in commands:
            keep_going = engine.handle_command(cmd)
            if not keep_going:
                break
        return engine, [line for line in out.getvalue().splitlines() if line]

    def testProtoverAndPing(self):
        _, lines = self._run_commands(['xboard', 'protover 2', 'ping 7', 'quit'])
        self.assertTrue(any(l.startswith('feature ') and 'myname="PyGreco"' in l and 'done=1' in l for l in lines))
        self.assertIn('pong 7', lines)

    def testForceAndGoAndUserMove(self):
        engine, lines = self._run_commands([
            'xboard',
            'protover 2',
            'new',
            'sd 2',
            'force',
            'usermove e2e4',
            'usermove e7e5',
            'go',
            'quit',
        ])
        moves = [l for l in lines if l.startswith('move ')]
        self.assertEqual(len(moves), 1)
        self.assertEqual(engine.board.moveSize, 3)

    def testIllegalMoveRejected(self):
        _, lines = self._run_commands(['new', 'usermove e2e5', 'quit'])
        self.assertIn('Illegal move: e2e5', lines)

    def testFoolsMateDetection(self):
        _, lines = self._run_commands([
            'new',
            'force',
            'usermove f2f3',
            'usermove e7e5',
            'usermove g2g4',
            'usermove d8h4',
            'quit',
        ])
        self.assertIn('0-1 {Black mates}', lines)

    def testStalemateDetection(self):
        _, lines = self._run_commands([
            'new',
            'force',
            'setboard k7/2Q5/8/8/8/8/8/7K w - - 0 1',
            'usermove c7b6',
            'quit',
        ])
        self.assertIn('1/2-1/2 {Stalemate}', lines)

    def testWaitStalematePosition(self):
        # Qa6 creates stalemate against Black king on a8 with White king on c7
        _, lines = self._run_commands([
            'new',
            'force',
            'setboard k7/2K5/1Q6/8/8/8/8/8 b - - 0 1',
            'go',
            'quit',
        ])
        self.assertIn('1/2-1/2 {Stalemate}', lines)

    def testEnPassantFromFen(self):
        _, lines = self._run_commands([
            'new',
            'force',
            'setboard rnbqkbnr/ppp1pppp/8/3pP3/8/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 2',
            'usermove e5d6',
            'quit',
        ])
        self.assertFalse(any(l.startswith('Illegal move:') for l in lines))

    def testPromotion(self):
        _, lines = self._run_commands([
            'new',
            'force',
            'setboard 4k3/P7/8/8/8/8/8/4K3 w - - 0 1',
            'usermove a7a8q',
            'quit',
        ])
        self.assertFalse(any(l.startswith('Illegal move:') for l in lines))

    def testUndoAndRemove(self):
        engine, _ = self._run_commands([
            'new',
            'sd 1',
            'usermove e2e4',  # engine replies
            'undo',
            'quit',
        ])
        self.assertEqual(engine.board.moveSize, 1)

        engine2, _ = self._run_commands([
            'new',
            'sd 1',
            'usermove e2e4',  # engine replies
            'remove',
            'quit',
        ])
        self.assertEqual(engine2.board.moveSize, 0)

    def testAlphaBetaCapturesFreeQueen(self):
        _, lines = self._run_commands([
            'new',
            'sd 2',
            'force',
            'setboard k7/4q3/8/8/4R3/8/8/4K3 w - - 0 1',
            'go',
            'quit',
        ])
        self.assertIn('move e4e7', lines)

    def testMoveLeavingKingInCheckIsIllegal(self):
        # White rook on e2 is pinned by Black rook on e8 to White king on e1
        _, lines = self._run_commands([
            'new',
            'force',
            'setboard 4r2k/8/8/8/8/8/4R3/4K3 w - - 0 1',
            'usermove e2a2',
            'quit',
        ])
        self.assertIn('Illegal move: e2a2', lines)

    def testQuicksortSingleElement(self):
        self.assertEqual(Generator.quicksort([1]), [1])

    def testPostThinkingOutput(self):
        _, lines = self._run_commands([
            'new',
            'post',
            'sd 2',
            'usermove e2e4',
            'quit',
        ])
        moves = [l for l in lines if l.startswith('move ')]
        self.assertEqual(len(moves), 1)
        # Expect at least one thinking line: "<ply> <score> <time> <nodes> <pv>"
        thinking = [l for l in lines if l and l[0].isdigit() and len(l.split()) >= 5]
        self.assertGreaterEqual(len(thinking), 1)


if __name__ == '__main__':
    unittest.main()
