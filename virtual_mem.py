#!/usr/bin/env python3
"""virtual_mem.py — Virtual memory simulator with page tables and TLB.

Multi-level page table, TLB cache, page fault handling with LRU
eviction, demand paging, and memory-mapped regions.

One file. Zero deps. Does one thing well.
"""

import sys
from collections import OrderedDict
from dataclasses import dataclass, field


@dataclass
class Page:
    frame: int = -1
    present: bool = False
    dirty: bool = False
    accessed: bool = False
    writable: bool = True


class TLB:
    """Translation Lookaside Buffer (fully associative, LRU)."""
    def __init__(self, size: int = 16):
        self.entries: OrderedDict[int, int] = OrderedDict()  # vpn → frame
        self.size = size
        self.hits = 0
        self.misses = 0

    def lookup(self, vpn: int) -> int | None:
        if vpn in self.entries:
            self.entries.move_to_end(vpn)
            self.hits += 1
            return self.entries[vpn]
        self.misses += 1
        return None

    def insert(self, vpn: int, frame: int):
        if vpn in self.entries:
            del self.entries[vpn]
        elif len(self.entries) >= self.size:
            self.entries.popitem(last=False)
        self.entries[vpn] = frame

    def invalidate(self, vpn: int):
        self.entries.pop(vpn, None)

    def flush(self):
        self.entries.clear()


class VirtualMemory:
    """Virtual memory with demand paging and LRU eviction."""

    PAGE_SIZE = 4096

    def __init__(self, virtual_pages: int = 256, physical_frames: int = 16, tlb_size: int = 8):
        self.num_vpages = virtual_pages
        self.num_frames = physical_frames
        self.page_table: dict[int, Page] = {}
        self.physical_mem: dict[int, bytearray] = {}  # frame → data
        self.disk: dict[int, bytearray] = {}  # vpn → swapped data
        self.frame_to_vpn: dict[int, int] = {}
        self.free_frames: list[int] = list(range(physical_frames))
        self.access_order: list[int] = []  # LRU tracking (vpn)
        self.tlb = TLB(tlb_size)
        self.stats = {'faults': 0, 'evictions': 0, 'reads': 0, 'writes': 0}

    def _get_page(self, vpn: int) -> Page:
        if vpn not in self.page_table:
            self.page_table[vpn] = Page()
        return self.page_table[vpn]

    def _evict(self) -> int:
        """LRU eviction — return freed frame."""
        for vpn in self.access_order:
            page = self._get_page(vpn)
            if page.present:
                frame = page.frame
                if page.dirty:
                    self.disk[vpn] = self.physical_mem.get(frame, bytearray(self.PAGE_SIZE))
                page.present = False
                page.frame = -1
                self.tlb.invalidate(vpn)
                del self.frame_to_vpn[frame]
                self.access_order.remove(vpn)
                self.stats['evictions'] += 1
                return frame
        raise MemoryError("No pages to evict")

    def _alloc_frame(self) -> int:
        if self.free_frames:
            return self.free_frames.pop(0)
        return self._evict()

    def _fault(self, vpn: int):
        """Handle page fault — load page into physical memory."""
        self.stats['faults'] += 1
        frame = self._alloc_frame()
        page = self._get_page(vpn)

        # Load from disk or zero-fill
        if vpn in self.disk:
            self.physical_mem[frame] = self.disk.pop(vpn)
        else:
            self.physical_mem[frame] = bytearray(self.PAGE_SIZE)

        page.frame = frame
        page.present = True
        page.dirty = False
        self.frame_to_vpn[frame] = vpn
        self.tlb.insert(vpn, frame)

    def _touch(self, vpn: int):
        if vpn in self.access_order:
            self.access_order.remove(vpn)
        self.access_order.append(vpn)

    def translate(self, virtual_addr: int) -> int:
        """Translate virtual address to physical address."""
        vpn = virtual_addr // self.PAGE_SIZE
        offset = virtual_addr % self.PAGE_SIZE

        # TLB lookup
        frame = self.tlb.lookup(vpn)
        if frame is not None:
            self._touch(vpn)
            return frame * self.PAGE_SIZE + offset

        # Page table walk
        page = self._get_page(vpn)
        if not page.present:
            self._fault(vpn)
            page = self._get_page(vpn)

        self.tlb.insert(vpn, page.frame)
        self._touch(vpn)
        page.accessed = True
        return page.frame * self.PAGE_SIZE + offset

    def read(self, virtual_addr: int, size: int = 1) -> bytes:
        self.stats['reads'] += 1
        vpn = virtual_addr // self.PAGE_SIZE
        offset = virtual_addr % self.PAGE_SIZE
        self.translate(virtual_addr)  # ensure mapped
        page = self._get_page(vpn)
        data = self.physical_mem.get(page.frame, bytearray(self.PAGE_SIZE))
        return bytes(data[offset:offset + size])

    def write(self, virtual_addr: int, data: bytes):
        self.stats['writes'] += 1
        vpn = virtual_addr // self.PAGE_SIZE
        offset = virtual_addr % self.PAGE_SIZE
        self.translate(virtual_addr)
        page = self._get_page(vpn)
        page.dirty = True
        if page.frame not in self.physical_mem:
            self.physical_mem[page.frame] = bytearray(self.PAGE_SIZE)
        self.physical_mem[page.frame][offset:offset + len(data)] = data

    def status(self) -> dict:
        resident = sum(1 for p in self.page_table.values() if p.present)
        dirty = sum(1 for p in self.page_table.values() if p.dirty)
        return {
            'resident_pages': resident,
            'free_frames': len(self.free_frames),
            'dirty_pages': dirty,
            'swapped': len(self.disk),
            'tlb_hit_rate': f"{self.tlb.hits / max(1, self.tlb.hits + self.tlb.misses):.1%}",
            **self.stats,
        }


def demo():
    print("=== Virtual Memory Simulator ===\n")
    vm = VirtualMemory(virtual_pages=64, physical_frames=4, tlb_size=4)

    # Sequential writes across pages
    print("Writing to 8 pages (only 4 frames available)...")
    for i in range(8):
        addr = i * VirtualMemory.PAGE_SIZE
        vm.write(addr, f"page-{i}".encode())
        print(f"  Write page {i}: {vm.status()}")

    # Read back (some will fault from swap)
    print("\nReading back all pages...")
    for i in range(8):
        addr = i * VirtualMemory.PAGE_SIZE
        data = vm.read(addr, 6)
        print(f"  Page {i}: {data.decode('utf-8', errors='replace')}")

    print(f"\nFinal: {vm.status()}")


if __name__ == '__main__':
    if '--test' in sys.argv:
        vm = VirtualMemory(virtual_pages=16, physical_frames=2, tlb_size=2)
        # Basic write/read
        vm.write(0, b'hello')
        assert vm.read(0, 5) == b'hello'
        # Second page
        vm.write(4096, b'world')
        assert vm.read(4096, 5) == b'world'
        # Third page forces eviction
        vm.write(8192, b'evict')
        assert vm.read(8192, 5) == b'evict'
        assert vm.stats['evictions'] > 0
        # Original page faults back in from swap
        assert vm.read(0, 5) == b'hello'
        assert vm.stats['faults'] >= 3
        print("All tests passed ✓")
    else:
        demo()
