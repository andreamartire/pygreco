"""Lightweight Python 3 compatibility layer for gmpy.mpz."""


class mpz(int):
    """Arbitrary-precision integer with gmpy.mpz bit-manipulation methods."""

    def setbit(self, index, value=1):
        if value:
            return mpz(self | (1 << index))
        return mpz(self & ~(1 << index))

    def getbit(self, index):
        return (self >> index) & 1

    def clrbit(self, index):
        return mpz(self & ~(1 << index))

    def __or__(self, other):
        return mpz(super().__or__(other))

    def __ror__(self, other):
        return mpz(int(other) | int(self))

    def __and__(self, other):
        return mpz(super().__and__(other))

    def __rand__(self, other):
        return mpz(int(other) & int(self))

    def __xor__(self, other):
        return mpz(super().__xor__(other))

    def __rxor__(self, other):
        return mpz(int(other) ^ int(self))

    def __invert__(self):
        return mpz(super().__invert__())

    def __lshift__(self, other):
        return mpz(super().__lshift__(other))

    def __rshift__(self, other):
        return mpz(super().__rshift__(other))
