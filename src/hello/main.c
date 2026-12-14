// SPDX-License-Identifier: GPL-2.0
/*
 * main.c (Modul hello) - minimales Hello-World-Kernelmodul.
 *
 * Wird in der QEMU-VM mit insmod geladen und danach mit rmmod entfernt.
 * Die Zeichenketten unten prüft auch der CI-Workflow.
 */
#include <linux/init.h>
#include <linux/module.h>
#include <linux/kernel.h>

static int __init hello_init(void)
{
	pr_info("hello: Hallo aus dem Kernel!\n");
	return 0;
}

static void __exit hello_exit(void)
{
	pr_info("hello: Tschuess aus dem Kernel!\n");
}

module_init(hello_init);
module_exit(hello_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("kernel-lab");
MODULE_DESCRIPTION("Hello-World-Modul fuer kernel-lab");
