// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// only an interface: no code to analyse, the task must still end as a result
interface IVault {
    function deposit() external payable;
    function withdraw(uint amount) external;
}
