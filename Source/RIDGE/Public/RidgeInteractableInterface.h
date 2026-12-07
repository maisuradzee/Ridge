#pragma once

#include "CoreMinimal.h"
#include "UObject/Interface.h"
#include "RidgeInteractableInterface.generated.h"

UINTERFACE(BlueprintType)
class RIDGE_API URidgeInteractableInterface : public UInterface
{
    GENERATED_BODY()
};

/**
 * Shared interaction contract for world actors such as NPCs, doors, job boards,
 * property entrances, shops, vehicles and public-transport stops.
 *
 * This is a dispatch contract only. Durable ownership, wallet and inventory
 * mutations must still be validated and committed by trusted backend services.
 */
class RIDGE_API IRidgeInteractableInterface
{
    GENERATED_BODY()

public:
    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "RIDGE|Interaction")
    bool CanBeInteractedWith(AController* InteractingController) const;

    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "RIDGE|Interaction")
    float GetInteractionDistance() const;

    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "RIDGE|Interaction")
    void Interact(AController* InteractingController);
};
