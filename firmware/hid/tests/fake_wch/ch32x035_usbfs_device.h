/* Test double, not a vendor SDK. No register addresses or real hardware. */
#ifndef TEST_WCH_USBFS_H
#define TEST_WCH_USBFS_H
#include <stdint.h>
#define DEF_UEP_CPY_LOAD 1
#define USBFS_UEP_T_RES_MASK 3
#define USBFS_UEP_T_RES_STALL 3
typedef struct { uint8_t UEP1_CTRL_H, UEP2_CTRL_H; } fake_usbfs_t;
extern fake_usbfs_t *USBFSD;
extern volatile uint8_t USBFS_DevConfig, USBFS_DevEnumStatus, USBFS_DevSleepStatus;
extern volatile uint8_t USBFS_Endp_Busy[8];
uint8_t USBFS_Endp_DataUp(uint8_t endpoint, uint8_t *data, uint16_t n, uint8_t mode);
#endif
