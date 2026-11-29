// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// only an abstract contract with an unimplemented function
abstract contract VaultBase {
    function withdraw(uint amount) public virtual;
}
