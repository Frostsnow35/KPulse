#include <stdio.h>
#include <string.h>
#include "../collector/json.h"

int main(void)
{
    FILE *stream = tmpfile();
    if (!stream)
        return 2;
    write_json_string(stream, "io\"\\\n\t");
    rewind(stream);
    char actual[32] = {0};
    if (!fgets(actual, sizeof(actual), stream))
        return 3;
    fclose(stream);
    return strcmp(actual, "\"io\\\"\\\\\\n\\t\"") == 0 ? 0 : 1;
}
