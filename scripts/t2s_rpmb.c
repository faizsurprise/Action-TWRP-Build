// Offline build tool for the JHZA6 recovery ramdisk. The only grant is
// the directory traversal present in Samsung's stock recovery policy.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sepol/kernel_to_conf.h>

int main(int argc, char **argv) {
    policydb_t p;
    policy_file_t file;
    policy_file_init(&file);
    file.type = PF_USE_STDIO;
    file.fp = stdin;
    if (argc != 2 || policydb_init(&p) || policydb_read(&p, &file, 0))
        return 1;
    if (!strcmp(argv[1], "describe"))
        return sepol_kernel_policydb_to_conf(stdout, &p) != 0;
    if (strcmp(argv[1], "restore-search"))
        return 1;
    type_datum_t *kernel = hashtab_search(p.p_types.table, "kernel");
    type_datum_t *block = hashtab_search(p.p_types.table, "block_device");
    class_datum_t *dir = hashtab_search(p.p_classes.table, "dir");
    if (!kernel || !block || !dir || kernel->flavor != TYPE_TYPE || block->flavor != TYPE_TYPE)
        return 2;
    perm_datum_t *search = hashtab_search(dir->permissions.table, "search");
    if (!search || !search->s.value || search->s.value > 32)
        return 3;
    avtab_key_t key = {
        .source_type = kernel->s.value, .target_type = block->s.value,
        .target_class = dir->s.value, .specified = AVTAB_ALLOWED
    };
    avtab_datum_t val = { .data = 1U << (search->s.value - 1) };
    if (avtab_search(&p.te_avtab, &key) || avtab_insert(&p.te_avtab, &key, &val))
        return 4;
    policy_file_init(&file);
    file.type = PF_USE_STDIO;
    file.fp = stdout;
    int error = policydb_write(&p, &file) || fflush(stdout);
    policydb_destroy(&p);
    return error;
}
