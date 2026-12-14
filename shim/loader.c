/*
 * Milestone 4: act as iBoot for xnu.
 *
 * mkpayload.py already resolved the kernel's chained fixups and built the
 * ADT, so this only has to: find the payload in the ABL ramdisk, copy the
 * segments to phys_base + (vmaddr - virt_base), place the ADT and
 * boot_args behind the kernel, and jump to the entry point with the MMU
 * and caches off, x0 = boot_args (physical).
 */
#include <stdint.h>
#include "console.h"
#include "fdt.h"
#include "loader.h"

#define BOOT_LINE_LENGTH	608
#define PAGE_16K		0x4000UL

struct payload_seg {
	uint64_t vmaddr, vmsize, file_off, file_size;
};

struct payload {
	char magic[8];
	uint32_t version, nsegs;
	uint64_t virt_base, entry_va, adt_off, adt_size, kernel_end;
	uint64_t phys_base, mem_size;
	char cmdline[BOOT_LINE_LENGTH];
	struct payload_seg segs[];
};

/* pexpert/pexpert/arm64/boot.h, Revision/Version 2 */
struct boot_video {
	uint64_t v_baseAddr, v_display, v_rowBytes, v_width, v_height, v_depth;
};

struct boot_args {
	uint16_t Revision, Version;
	uint64_t virtBase, physBase, memSize, topOfKernelData;
	struct boot_video Video;
	uint32_t machineType;
	uint64_t deviceTreeP;
	uint32_t deviceTreeLength;
	char CommandLine[BOOT_LINE_LENGTH];
	uint64_t bootFlags, memSizeActual;
};

_Static_assert(__builtin_offsetof(struct payload, segs) == 0x2a8, "payload header layout");
_Static_assert(__builtin_offsetof(struct boot_args, Video) == 40, "boot_args layout");
_Static_assert(__builtin_offsetof(struct boot_args, CommandLine) == 108, "boot_args layout");
_Static_assert(sizeof(struct boot_args) == 736, "boot_args layout");

/* MMU off: byte copies avoid reading past a non-8-byte payload tail. */
static void copy_bytes(uintptr_t dst, uintptr_t src, uint64_t n)
{
	volatile uint8_t *d = (volatile uint8_t *)dst;
	volatile const uint8_t *s = (volatile const uint8_t *)src;
	for (uint64_t i = 0; i < n; i++)
		d[i] = s[i];
}

static void zero_bytes(uintptr_t dst, uint64_t n)
{
	volatile uint8_t *d = (volatile uint8_t *)dst;
	for (uint64_t i = 0; i < n; i++)
		d[i] = 0;
}

static int range_ok(uint64_t off, uint64_t len, uint64_t total)
{
	return off <= total && len <= total - off;
}

static int add_ok(uint64_t a, uint64_t b, uint64_t *out)
{
	if (b > UINT64_MAX - a)
		return 0;
	*out = a + b;
	return 1;
}

static int magic_ok(const char *m)
{
	static const char want[] = "SWEETXNU";
	for (int i = 0; i < 8; i++)
		if (m[i] != want[i])
			return 0;
	return 1;
}

typedef void (*xnu_entry_t)(uint64_t boot_args_pa);

const char *loader_boot(uintptr_t dtb)
{
	uint64_t rd_start, rd_end, phys_end;

	if (!fdt_chosen_u64(dtb, "linux,initrd-start", &rd_start) ||
	    !fdt_chosen_u64(dtb, "linux,initrd-end", &rd_end))
		return "no initrd in /chosen";
	if (rd_end <= rd_start || (rd_start & 7))
		return "bad initrd range";
	uint64_t rd_size = rd_end - rd_start;
	if (rd_size < sizeof(struct payload))
		return "short payload";
	con_hex2("INITRD", "lo=", rd_start, "hi=", rd_end);

	const struct payload *p = (const struct payload *)rd_start;
	if (!magic_ok(p->magic))
		return "no SWEETXNU payload";
	if (p->version != 1 || p->nsegs == 0 || p->nsegs > 32 ||
	    (p->adt_off & 7) || (p->adt_size & 7))
		return "bad payload header";

	uint64_t seg_bytes = (uint64_t)p->nsegs * sizeof(struct payload_seg);
	if (!range_ok(sizeof(struct payload), seg_bytes, rd_size) ||
	    p->adt_off < sizeof(struct payload) + seg_bytes ||
	    !range_ok(p->adt_off, p->adt_size, rd_size) ||
	    p->adt_size == 0 || p->adt_size > UINT32_MAX)
		return "payload table/ADT out of bounds";
	if (p->virt_base == 0 || p->mem_size == 0 ||
	    !add_ok(p->phys_base, p->mem_size, &phys_end) ||
	    p->kernel_end < p->virt_base ||
	    p->kernel_end - p->virt_base > p->mem_size)
		return "invalid kernel memory range";

	uint64_t pa_of_va_base = p->phys_base - p->virt_base;
	con_hex2("PHYS", "base=", p->phys_base, "size=", p->mem_size);
	con_hex("VIRT", p->virt_base);
	con_hex("ENTRY", p->entry_va);

	/* The source payload must not overlap the physical memory being populated. */
	if (rd_start < phys_end && rd_end > p->phys_base)
		return "ramdisk overlaps kernel memory";

	int entry_found = 0;
	for (uint32_t i = 0; i < p->nsegs; i++) {
		const struct payload_seg *s = &p->segs[i];
		uint64_t delta, dst, file_end;
		if (s->vmaddr < p->virt_base)
			return "segment below virt_base";
		delta = s->vmaddr - p->virt_base;
		if (delta > p->mem_size || s->vmsize > p->mem_size - delta ||
		    s->file_size > s->vmsize ||
		    !range_ok(s->file_off, s->file_size, rd_size) ||
		    !add_ok(s->vmaddr, s->vmsize, &file_end) ||
		    !add_ok(p->phys_base, delta, &dst))
			return "segment out of bounds";
		if (p->entry_va >= s->vmaddr && p->entry_va < file_end)
			entry_found = 1;
		copy_bytes((uintptr_t)dst, (uintptr_t)(rd_start + s->file_off), s->file_size);
		zero_bytes((uintptr_t)(dst + s->file_size), s->vmsize - s->file_size);
	}
	if (!entry_found)
		return "entry outside kernel segments";

	/* Place ADT and boot_args after the kernel, inside the declared RAM window. */
	uint64_t kernel_delta = p->kernel_end - p->virt_base;
	if (kernel_delta > p->mem_size || p->adt_size > p->mem_size - kernel_delta)
		return "ADT outside kernel memory";
	uint64_t adt_pa = p->phys_base + kernel_delta;
	uint64_t ba_unaligned, ba_pa, top;
	if (!add_ok(adt_pa, p->adt_size, &ba_unaligned) ||
	    !add_ok(ba_unaligned, PAGE_16K - 1, &ba_unaligned))
		return "boot_args address overflow";
	ba_pa = ba_unaligned & ~(PAGE_16K - 1);
	if (!add_ok(ba_pa, PAGE_16K, &top) || top > phys_end)
		return "boot_args outside kernel memory";
	copy_bytes((uintptr_t)adt_pa, (uintptr_t)(rd_start + p->adt_off), p->adt_size);
	zero_bytes((uintptr_t)ba_pa, PAGE_16K);

	volatile struct boot_args *ba = (volatile struct boot_args *)ba_pa;
	ba->Revision = 2;
	ba->Version = 2;
	ba->virtBase = p->virt_base;
	ba->physBase = p->phys_base;
	ba->memSize = p->mem_size;
	ba->topOfKernelData = top;
	ba->Video.v_baseAddr = FB_BASE;
	ba->Video.v_display = 1;
	ba->Video.v_rowBytes = FB_STRIDE;
	ba->Video.v_width = FB_W;
	ba->Video.v_height = FB_H;
	ba->Video.v_depth = 32;
	ba->deviceTreeP = adt_pa - pa_of_va_base;
	ba->deviceTreeLength = (uint32_t)p->adt_size;
	for (int i = 0; i < BOOT_LINE_LENGTH; i++)
		ba->CommandLine[i] = p->cmdline[i];
	ba->memSizeActual = p->mem_size;
	con_hex2("SEGS", "n=", p->nsegs, "end=", p->kernel_end + pa_of_va_base);
	con_hex2("BOOTARG", "pa=", ba_pa, "top=", top);

	uintptr_t entry_pa = p->entry_va + pa_of_va_base;
	con_hex("JUMP", entry_pa);
	con_str("XNU", "jumping (fbcon clears screen)");

	__asm__ volatile("dsb sy; ic iallu; dsb sy; isb" ::: "memory");
	((xnu_entry_t)entry_pa)(ba_pa);
	return "xnu returned";
}
