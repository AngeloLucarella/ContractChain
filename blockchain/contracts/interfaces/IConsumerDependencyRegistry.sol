// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

interface IConsumerDependencyRegistry {
    function getGovernanceAddress() external view returns (address);

    function getConsumers(bytes32 apiId) external view returns (address[] memory);
}