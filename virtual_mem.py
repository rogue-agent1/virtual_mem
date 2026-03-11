#!/usr/bin/env python3
"""Virtual memory with page table and TLB."""
import sys, collections
class MMU:
    def __init__(self,phys_pages=8,page_size=4096,tlb_size=4):
        self.pt={}; self.phys=[None]*phys_pages; self.tlb=collections.OrderedDict()
        self.ps=page_size; self.tlb_size=tlb_size
        self.free=list(range(phys_pages)); self.faults=self.tlb_hits=self.accesses=0
    def translate(self,vaddr):
        self.accesses+=1; page=vaddr//self.ps; offset=vaddr%self.ps
        # TLB check
        if page in self.tlb: self.tlb_hits+=1; self.tlb.move_to_end(page); return self.tlb[page]*self.ps+offset
        # Page table check
        if page in self.pt: frame=self.pt[page]
        else:
            self.faults+=1
            if self.free: frame=self.free.pop(0)
            else: victim=min(self.pt,key=lambda p:list(self.tlb.keys()).index(p) if p in self.tlb else -1)
                  frame=self.pt.pop(victim); self.tlb.pop(victim,None)
            self.pt[page]=frame; self.phys[frame]=page
        # Update TLB
        self.tlb[page]=frame
        if len(self.tlb)>self.tlb_size: self.tlb.popitem(last=False)
        return frame*self.ps+offset
    def stats(self):
        print(f"  Accesses: {self.accesses}, Faults: {self.faults} ({self.faults/max(1,self.accesses)*100:.0f}%), TLB hits: {self.tlb_hits} ({self.tlb_hits/max(1,self.accesses)*100:.0f}%)")
mmu=MMU()
addrs=[0x1000,0x1004,0x2000,0x1008,0x3000,0x1000,0x4000,0x5000,0x1000,0x2004]
print("Virtual Memory Simulation:")
for va in addrs:
    pa=mmu.translate(va); print(f"  VA 0x{va:04x} → PA 0x{pa:04x}")
mmu.stats()
