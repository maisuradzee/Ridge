#include "RidgeWorldMeshActor.h"

#include "ProceduralMeshComponent.h"
#include "Materials/MaterialInterface.h"

ARidgeWorldMeshActor::ARidgeWorldMeshActor()
{
    PrimaryActorTick.bCanEverTick = false;

    ProceduralMesh = CreateDefaultSubobject<UProceduralMeshComponent>(TEXT("RIDGEWorldMesh"));
    SetRootComponent(ProceduralMesh);
    ProceduralMesh->SetMobility(EComponentMobility::Static);
    ProceduralMesh->bUseAsyncCooking = true;
    ProceduralMesh->SetCollisionProfileName(TEXT("BlockAll"));
    ProceduralMesh->SetCanEverAffectNavigation(false);
}

bool ARidgeWorldMeshActor::BuildWorldMesh(
    const TArray<FVector>& Vertices,
    const TArray<int32>& Triangles,
    const bool bCreateCollision,
    const bool bAffectNavigation
)
{
    if (Vertices.Num() < 3 || Triangles.Num() < 3 || (Triangles.Num() % 3) != 0)
    {
        return false;
    }

    for (const FVector& Vertex : Vertices)
    {
        if (Vertex.ContainsNaN())
        {
            return false;
        }
    }

    for (const int32 Index : Triangles)
    {
        if (!Vertices.IsValidIndex(Index))
        {
            return false;
        }
    }

    TArray<FVector2D> UV0;
    UV0.Reserve(Vertices.Num());

    // World-space centimetres are retained in UVs at a coarse 1 m tiling scale.
    for (const FVector& Vertex : Vertices)
    {
        UV0.Emplace(Vertex.X / 100.0, Vertex.Y / 100.0);
    }

    ProceduralMesh->ClearAllMeshSections();
    ProceduralMesh->SetCollisionEnabled(
        bCreateCollision ? ECollisionEnabled::QueryAndPhysics : ECollisionEnabled::NoCollision
    );
    ProceduralMesh->SetCanEverAffectNavigation(bCreateCollision && bAffectNavigation);
    ProceduralMesh->CreateMeshSection(
        0,
        Vertices,
        Triangles,
        TArray<FVector>(),
        UV0,
        TArray<FColor>(),
        TArray<FProcMeshTangent>(),
        bCreateCollision
    );

    if (SurfaceMaterial)
    {
        ProceduralMesh->SetMaterial(0, SurfaceMaterial);
    }

    return ProceduralMesh->GetNumSections() == 1;
}

void ARidgeWorldMeshActor::SetWorldMaterial(UMaterialInterface* Material)
{
    SurfaceMaterial = Material;
    if (ProceduralMesh && SurfaceMaterial)
    {
        ProceduralMesh->SetMaterial(0, SurfaceMaterial);
    }
}

void ARidgeWorldMeshActor::ClearWorldMesh()
{
    if (ProceduralMesh)
    {
        ProceduralMesh->ClearAllMeshSections();
    }
}
