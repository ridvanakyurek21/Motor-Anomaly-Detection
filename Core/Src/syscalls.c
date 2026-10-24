/**
 ******************************************************************************
 * @file      syscalls.c
 * @brief     STM32CubeIDE system calls with ITM/SWV printf output
 ******************************************************************************
 */

#include <sys/stat.h>
#include <stdlib.h>
#include <errno.h>
#include <stdio.h>
#include <signal.h>
#include <time.h>
#include <sys/time.h>
#include <sys/times.h>
#include <stdint.h>
#include "stm32f4xx.h"

/* --------------------------------------------------------------------------
 * ITM register definitions
 * -------------------------------------------------------------------------- */

static void ITM_WriteChar(uint8_t ch, uint32_t *budget)
{
    /* Debugger configures SWO; never enable trace or wait for a missing probe. */
    if ((CoreDebug->DEMCR & CoreDebug_DEMCR_TRCENA_Msk) &&
        (ITM->TCR & ITM_TCR_ITMENA_Msk) && (ITM->TER & 1U) &&
        *budget != 0U) {
        while(ITM->PORT[0].u32==0U && *budget!=0U) { --*budget; }
        if(*budget==0U) { return; }
        (void)ITM_SendChar((uint32_t)ch);
    }
}

/* --------------------------------------------------------------------------
 * Environment
 * -------------------------------------------------------------------------- */

char *__env[1] = { 0 };
char **environ = __env;


/* --------------------------------------------------------------------------
 * Monitor handles
 * -------------------------------------------------------------------------- */

void initialise_monitor_handles(void)
{
}


/* --------------------------------------------------------------------------
 * Process ID
 * -------------------------------------------------------------------------- */

int _getpid(void)
{
    return 1;
}


/* --------------------------------------------------------------------------
 * Kill
 * -------------------------------------------------------------------------- */

int _kill(int pid, int sig)
{
    (void)pid;
    (void)sig;

    errno = EINVAL;

    return -1;
}


/* --------------------------------------------------------------------------
 * Exit
 * -------------------------------------------------------------------------- */

void _exit(int status)
{
    _kill(status, -1);

    while (1)
    {
        /* Program terminated */
    }
}


/* --------------------------------------------------------------------------
 * Read
 *
 * Standard input is not implemented.
 * This project uses ITM for printf output.
 * -------------------------------------------------------------------------- */

__attribute__((weak))
int _read(int file, char *ptr, int len)
{
    (void)file;
    (void)ptr;
    (void)len;

    errno = EAGAIN;

    return -1;
}


/* --------------------------------------------------------------------------
 * Write
 *
 * Routes printf output to ITM Stimulus Port 0.
 * -------------------------------------------------------------------------- */

__attribute__((weak))
int _write(int file, char *ptr, int len)
{
    (void)file;

    if (ptr == NULL || len < 0)
    {
        errno = EINVAL;
        return -1;
    }

    uint32_t budget=131072U;
    for (int i = 0; i < len; i++)
    {
        ITM_WriteChar((uint8_t)ptr[i], &budget);
    }

    return len;
}


/* --------------------------------------------------------------------------
 * Close
 * -------------------------------------------------------------------------- */

int _close(int file)
{
    (void)file;

    return -1;
}


/* --------------------------------------------------------------------------
 * File status
 * -------------------------------------------------------------------------- */

int _fstat(int file, struct stat *st)
{
    (void)file;

    if (st == NULL)
    {
        errno = EINVAL;
        return -1;
    }

    st->st_mode = S_IFCHR;

    return 0;
}


/* --------------------------------------------------------------------------
 * Is terminal
 * -------------------------------------------------------------------------- */

int _isatty(int file)
{
    (void)file;

    return 1;
}


/* --------------------------------------------------------------------------
 * Seek
 * -------------------------------------------------------------------------- */

int _lseek(int file, int ptr, int dir)
{
    (void)file;
    (void)ptr;
    (void)dir;

    return 0;
}


/* --------------------------------------------------------------------------
 * Open
 * -------------------------------------------------------------------------- */

int _open(char *path, int flags, ...)
{
    (void)path;
    (void)flags;

    errno = ENOENT;

    return -1;
}


/* --------------------------------------------------------------------------
 * Wait
 * -------------------------------------------------------------------------- */

int _wait(int *status)
{
    (void)status;

    errno = ECHILD;

    return -1;
}


/* --------------------------------------------------------------------------
 * Unlink
 * -------------------------------------------------------------------------- */

int _unlink(char *name)
{
    (void)name;

    errno = ENOENT;

    return -1;
}


/* --------------------------------------------------------------------------
 * Times
 * -------------------------------------------------------------------------- */

int _times(struct tms *buf)
{
    (void)buf;

    return -1;
}


/* --------------------------------------------------------------------------
 * Stat
 * -------------------------------------------------------------------------- */

int _stat(char *file, struct stat *st)
{
    (void)file;

    if (st == NULL)
    {
        errno = EINVAL;
        return -1;
    }

    st->st_mode = S_IFCHR;

    return 0;
}


/* --------------------------------------------------------------------------
 * Link
 * -------------------------------------------------------------------------- */

int _link(char *old, char *new)
{
    (void)old;
    (void)new;

    errno = EMLINK;

    return -1;
}


/* --------------------------------------------------------------------------
 * Fork
 * -------------------------------------------------------------------------- */

int _fork(void)
{
    errno = EAGAIN;

    return -1;
}


/* --------------------------------------------------------------------------
 * Execute program
 * -------------------------------------------------------------------------- */

int _execve(char *name, char **argv, char **env)
{
    (void)name;
    (void)argv;
    (void)env;

    errno = ENOMEM;

    return -1;
}
