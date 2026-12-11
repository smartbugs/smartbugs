// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// positive: authorization with tx.origin (SWC-115)
contract TxOriginPos {
    address owner;
    constructor() { owner = msg.sender; }
    function withdrawAll(address to) public {
        require(tx.origin == owner);
        payable(to).transfer(address(this).balance);
    }
    receive() external payable {}
}
